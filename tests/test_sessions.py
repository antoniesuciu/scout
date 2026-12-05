import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from scout import config, engines
from scout import app


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.root=Path(self.directory.name)
        for folder,auth in [('claude','.credentials.json'),('codex','auth.json')]:
            target=self.root/folder;target.mkdir(parents=True)
            (target/auth).write_text('{"test_auth_only":true}')
            (target/'settings.json').write_text('{"hooks":{"SessionStart":"record-memory"},"skills":["coding"]}')
            (target/'AGENTS.md').write_text('Private global instructions must not be loaded')
        self.environment=patch.dict(os.environ,CLAUDE_CONFIG_DIR=str(self.root/'claude'),
                                    CODEX_HOME=str(self.root/'codex'))
        self.environment.start()
        self.program=patch('scout.engines.shutil.which',side_effect=lambda name:'/bin/'+name)
        self.program.start()

    def tearDown(self):
        self.program.stop();self.environment.stop();self.directory.cleanup()

    def test_claude_isolates_hooks_skills_memory_and_persistence(self):
        with engines.session('claude','opus') as launch:
            self.assertEqual(launch.argv[launch.argv.index('--model')+1],'opus')
            for flag in ('--safe-mode','--strict-mcp-config','--disable-slash-commands','--no-session-persistence'):
                self.assertIn(flag,launch.argv)
            home=Path(launch.env['CLAUDE_CONFIG_DIR'])
            self.assertEqual({p.name for p in home.iterdir()},{'.credentials.json'})
            self.assertTrue((home/'.credentials.json').is_symlink())
            override=json.loads(launch.argv[launch.argv.index('--settings')+1])
            self.assertTrue(override['disableAllHooks']);self.assertFalse(override['autoMemoryEnabled'])
            self.assertEqual(list(Path(launch.cwd).iterdir()),[])
            temporary=home.parent
        self.assertFalse(temporary.exists())

    def test_codex_uses_auth_only_home_and_no_skill_catalog(self):
        with engines.session('codex','my-model') as launch:
            home=Path(launch.env['CODEX_HOME'])
            self.assertNotEqual(home,self.root/'codex')
            self.assertEqual({p.name for p in home.iterdir()},{'auth.json'})
            for value in ('hooks','plugins','skills.include_instructions=false','skills.bundled.enabled=false','skip_host_skill_discovery','--ephemeral'):
                self.assertIn(value,launch.argv)
            self.assertEqual(launch.argv[launch.argv.index('--model')+1],'my-model')
            instruction=next(arg for arg in launch.argv if arg.startswith('model_instructions_file='))
            self.assertEqual(Path(json.loads(instruction.split('=',1)[1])).read_text(),engines.SYSTEM)

    def test_agy_denies_every_tool_and_reads_whole_prompt_from_stdin(self):
        with engines.session('agy','gemini-4-hydrogen-low') as launch:
            rules=json.loads(launch.argv[launch.argv.index('--settings')+1])['permissions']
            self.assertEqual(rules['allow'],[])
            self.assertIn('command(*)',rules['deny']);self.assertIn('mcp(*)',rules['deny'])
            self.assertIn('--sandbox',launch.argv);self.assertNotIn('--dangerously-skip-permissions',launch.argv)
            self.assertNotIn('-p',launch.argv)  # -p ignores stdin
            self.assertEqual(launch.argv[launch.argv.index('--input-format')+1],'text')
            self.assertEqual(launch.argv[launch.argv.index('--model')+1],'gemini-4-hydrogen-low')
            self.assertEqual(list(Path(launch.cwd).iterdir()),[])

    def test_effort_reaches_each_cli_in_its_own_form(self):
        with engines.session('claude','haiku',effort='medium') as launch:
            self.assertEqual(launch.argv[launch.argv.index('--effort')+1],'medium')
        with engines.session('codex','light-model',effort='low') as launch:
            self.assertIn('model_reasoning_effort="low"',launch.argv)
            self.assertLess(launch.argv.index('model_reasoning_effort="low"'),launch.argv.index('exec'))
        with engines.session('agy','gemini-4-hydrogen',effort='medium') as launch:
            self.assertEqual(launch.argv[launch.argv.index('--model')+1],'gemini-4-hydrogen-medium')
            self.assertNotIn('--effort',launch.argv)
        with engines.session('agy','',effort='low') as launch:
            self.assertEqual(launch.argv[launch.argv.index('--effort')+1],'low')
        with self.assertRaisesRegex(ValueError,'low or medium'):
            with engines.session('claude','haiku',effort='max'):
                pass

    def test_configured_context_is_forbidden_for_headless_jobs(self):
        with self.assertRaisesRegex(ValueError,'always run isolated'):
            with engines.session('claude',configured=True):
                self.fail('Configured headless session was allowed')

    def test_configured_interactive_terminal_retains_user_setup(self):
        with engines.session('claude','sonnet',interactive=True,configured=True,project=self.root) as launch:
            self.assertEqual(launch.cwd,str(self.root))
            self.assertNotIn('-p',launch.argv)
            self.assertNotIn('--safe-mode',launch.argv)
            self.assertEqual(launch.env['CLAUDE_CONFIG_DIR'],str(self.root/'claude'))

    def test_agy_gets_instructions_ahead_of_transcript_and_usage_reaches_caller(self):
        def execute(argv,prompt,cwd,timeout,env):
            self.assertTrue(prompt.startswith(engines.SYSTEM) and prompt.endswith('transcript'))
            return json.dumps({'status':'SUCCESS','response':'answer','usage':{'total_tokens':5}})
        with patch('scout.engines.execute',side_effect=execute):
            answer,usage=engines.run('agy','transcript',{'selected_model':'gemini-4-hydrogen-low'})
        self.assertEqual(answer,'answer');self.assertEqual(usage,{'total_tokens':5})

    def test_cache_keys_include_every_providers_model(self):
        video={'id':'a','transcript':'A transcript'}
        for provider in config.PROVIDERS:
            first=app.cache_key(video,provider,'en',{'selected_model':'light'}, {'depth':'text'})
            second=app.cache_key(video,provider,'en',{'selected_model':'heavy'}, {'depth':'text'})
            self.assertNotEqual(first,second,provider)

    def test_models_cannot_be_command_arguments(self):
        for model in ('--yolo','model; touch file','model\n--tools', ['haiku']):
            with self.assertRaises(ValueError):
                config.model_name(model)

    def test_codex_api_key_auth_is_refused_before_call(self):
        (self.root/'codex/auth.json').write_text('{"auth_mode":"api_key","OPENAI_API_KEY":"dummy-never-used"}')
        with self.assertRaisesRegex(RuntimeError,'subscription login'):
            with engines.session('codex'):
                self.fail('API-key session was allowed')

    def test_model_suggestions_read_only_non_secret_catalog_fields(self):
        (self.root/'codex/models_cache.json').write_text(json.dumps({'models':[
            {'slug':'light-model','visibility':'list','private_metadata':'never-return','description':'Fast model.'},
            {'slug':'big-model','visibility':'list','description':'Our most capable model.'},
            {'slug':'old-model','visibility':'list','description':'Legacy model.'},
            {'slug':'hidden-model','visibility':'hide'}, {'slug':'--bad'}]}))
        choices=engines.model_choices()
        self.assertEqual(choices['codex'],['light-model'])
        self.assertEqual(choices['claude'],['haiku','sonnet'])
        self.assertNotIn('never-return',json.dumps(choices))


class DesktopPathTests(unittest.TestCase):
    def test_nvm_cli_found_without_shell_path_and_its_node_comes_first(self):
        with tempfile.TemporaryDirectory() as home:
            for version in ('v9.1.0','v22.2.0'):
                bin=Path(home)/'.nvm/versions/node'/version/'bin';bin.mkdir(parents=True)
                (bin/'codex').write_text('#!/bin/sh\n');(bin/'codex').chmod(0o755)
            with patch.dict(os.environ,HOME=home,PATH='/usr/bin:/bin'):
                newest=str(Path(home)/'.nvm/versions/node/v22.2.0/bin')
                self.assertEqual(engines.which('codex'),newest+'/codex')
                self.assertTrue(engines.available()['codex'])
                with engines.session('codex') as launch:
                    self.assertEqual(launch.env['PATH'].split(os.pathsep)[:2],[newest,'/usr/bin'])


class AgyModelListTests(unittest.TestCase):
    def test_agy_models_listing_becomes_suggestions_and_bad_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            fake=Path(directory)/'agy'
            fake.write_text('#!/bin/sh\necho "Fetching available models..."\nprintf "gemini-4-hydrogen-high\\tGemini 4 Hydrogen (High)\\n--evil\\tBad\\ngemini-4-hydrogen-low\\tLow\\nclaude-opus-5-5-low\\tOpus\\ngemini-pro-orchestrator-low\\tOrch\\n"\n')
            fake.chmod(0o755)
            with patch('scout.engines.which',return_value=str(fake)),patch.object(engines,'AGY_MODELS',[]):
                engines.load_agy_models()
                self.assertEqual(engines.model_choices()['agy'],['gemini-4-hydrogen'])
