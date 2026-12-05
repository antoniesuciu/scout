/* Themed single-choice dropdown (button + ARIA listbox). A native <select> opens an unthemed GTK popup in the desktop window. */
globalThis.Dropdown=class{
  constructor(root,{label,onChange}){
    Object.assign(this,{root,onChange,value:'',options:[]});
    root.classList.add('dd');
    root.innerHTML=`<button type="button" class="field dd-button" aria-haspopup="listbox" aria-expanded="false"><span class="dd-value"></span><svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m3 4.5 3 3 3-3"/></svg></button><ul class="dd-list" role="listbox" tabindex="-1" hidden></ul>`;
    this.button=root.querySelector('.dd-button');this.list=root.querySelector('.dd-list');
    this.button.setAttribute('aria-label',label);this.list.setAttribute('aria-label',label);
    this.button.onclick=()=>this.list.hidden?this.open():this.close();
    this.button.onkeydown=event=>{if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();this.open();}};
    this.list.onclick=event=>{const option=event.target.closest('[role="option"]');if(option)this.choose(option.dataset.v);};
    this.list.onkeydown=event=>this.key(event);
    document.addEventListener('pointerdown',event=>{if(!this.list.hidden&&!root.contains(event.target))this.close(false);});
  }
  /** options: [[value,label]]; rebuilt only when changed, so polling never disturbs an open list. */
  set(options,value){
    this.options=options;this.value=value;
    const id=this.root.id;
    Motion.html(this.list,options.map(([v,label],i)=>`<li role="option" id="${id}-o${i}" data-v="${esc(v)}" aria-selected="${v===value}">${esc(label)}</li>`).join(''));
    this.root.querySelector('.dd-value').textContent=(options.find(([v])=>v===value)||['',value])[1];
  }
  open(){
    Motion.show(this.list);this.button.setAttribute('aria-expanded','true');
    this.move(Math.max(0,this.options.findIndex(([v])=>v===this.value)));this.list.focus();
  }
  close(focus=true){
    if(this.list.hidden)return;
    this.list.hidden=true;this.button.setAttribute('aria-expanded','false');if(focus)this.button.focus();
  }
  move(index){
    const items=[...this.list.querySelectorAll('[role="option"]')];if(!items.length)return;
    this.active=(index+items.length)%items.length;
    items.forEach((item,i)=>item.classList.toggle('active',i===this.active));
    this.list.setAttribute('aria-activedescendant',items[this.active].id);items[this.active].scrollIntoView?.({block:'nearest'});
  }
  key(event){
    const moves={ArrowDown:this.active+1,ArrowUp:this.active-1,Home:0,End:this.options.length-1};
    if(event.key in moves){event.preventDefault();this.move(moves[event.key]);}
    else if(event.key==='Enter'||event.key===' '){event.preventDefault();this.choose(this.options[this.active][0]);}
    else if(event.key==='Escape'){event.preventDefault();this.close();}
    else if(event.key==='Tab')this.close(false);
  }
  choose(value){this.close();if(value!==this.value){this.value=value;this.onChange(value);}}
};
