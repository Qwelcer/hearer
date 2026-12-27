
const $=id=>document.getElementById(id);
const systemTheme=matchMedia('(prefers-color-scheme: light)');
let themeMode='system';
function setTheme(mode){
  themeMode=mode;
  $('themeMode').value=mode;
  document.documentElement.dataset.theme=mode==='system'?(systemTheme.matches?'light':'dark'):mode;
}
systemTheme.addEventListener('change',()=>setTheme(themeMode));

async function saveSetting(control, update){
  const error=$('settingsError');
  error.hidden=true;
  control.disabled=true;
  try { await update(); }
  catch(failure) {
    error.textContent=String(failure);
    error.hidden=false;
  } finally { control.disabled=false; }
}
$('openSettings').disabled=true;
$('openSettings').onclick=()=>$('settings').showModal();
$('themeMode').onchange=()=>{
  const mode=$('themeMode').value;
  setTheme(themeMode);
  saveSetting($('themeMode'),async()=>setTheme(await api.theme(mode)));
};
$('chooseFolder').onclick=()=>saveSetting($('chooseFolder'),async()=>{
  const folder=await api.choose_folder();
  if(folder) $('storagePath').textContent=folder;
});
const svg=(p,w=18)=>'<svg viewBox="0 0 24 24" width="'+w+'" height="'+w+'" aria-hidden="true">'+p+'</svg>';
const icons={search:svg('<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4 4"/>'),mic:svg('<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/>'),meeting:svg('<path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/>'),calendar:svg('<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/>'),clock:svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),copy:svg('<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>'),headphones:svg('<path d="M4 13v-2a8 8 0 0 1 16 0v2M4 13h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zm16 0h-3a2 2 0 0 0-2 2v3a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2z"/>'),play:svg('<path d="m9 5 12 7-12 7z" fill="currentColor" stroke="none"/>'),pause:svg('<path d="M9 5v14M15 5v14" stroke-width="3"/>')};
$('searchIcon').innerHTML=icons.search;$('mic').innerHTML=icons.mic;$('copyIcon').innerHTML=icons.copy;const folder=svg('<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),file=svg('<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 15h1l2-3v6l2-3h1"/>');$('fileIcon').innerHTML=file;$('folderIcon').innerHTML=folder;$('dialogFileIcon').innerHTML=file;$('pauseIcon').innerHTML=icons.pause;
let api, meetings = [], selected = null, state = {}, revision = -1;
const fmt = n => String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0');
const elapsed = n => String(Math.floor(n / 3600)).padStart(2, '0') + ':' + fmt(n % 3600);
const dateLabel = s => new Date(s + 'T12:00:00').toLocaleDateString('ru-RU', {day:'numeric', month:'long'});
const labels = {ready:'Готово', processing:'Транскрибируется', error:'Без расшифровки'};
const element = (tag, cls, content) => {
  const node=document.createElement(tag); node.className=cls;
  if(content !== undefined) node.textContent=content; return node;
};
function toast(message) {
  $('toast').textContent=message; $('toast').classList.add('show');
  clearTimeout(toast.timer); toast.timer=setTimeout(()=>$('toast').classList.remove('show'),2400);
}
function renderHistory() {
  const q=$('search').value.toLowerCase().trim(), list=$('history');
  const top=list.scrollTop;
  list.replaceChildren(); $('count').textContent=meetings.length;
  let previous='';
  for(const meeting of meetings.filter(m=>m.title.toLowerCase().includes(q)||
      m.timeline.some(s=>s.text.toLowerCase().includes(q)))) {
    if(previous!==meeting.date) {
      previous=meeting.date; list.append(element('div','group',dateLabel(previous)));
    }
    const card=element('button','meeting'+(meeting.id===selected?' active':''));
    const icon=element('span','meeting-icon'); icon.innerHTML=icons.meeting;
    const details=element('span','meeting-details');
    const meta=element('span','meeting-meta');
    meta.append(element('span','',meeting.time),element('span','',fmt(meeting.duration)));
    const status=meeting.id===state.current && state.recording ?
      (state.paused?'На паузе':'Идёт запись'):labels[meeting.state];
    details.append(element('span','meeting-name',meeting.title),meta,
        element('span','status-mini '+meeting.state,status));
    card.append(icon,details); card.onclick=()=>{selected=meeting.id;render()};
    list.append(card);
  }
  if(!list.children.length) list.append(element('div','noresults',q?'Встречи не найдены':'Записанных встреч пока нет'));
  list.scrollTop=top;
}
function render() {
  renderHistory();
  const m=meetings.find(item=>item.id===selected);
  const t=$('transcript'), follow=t.scrollHeight-t.scrollTop-t.clientHeight<30, top=t.scrollTop;
  $('meetingTitle').textContent=m?.title || 'Новая встреча';
  $('meetingInfo').replaceChildren();
  if(m) {
    $('meetingInfo').append(document.createTextNode(dateLabel(m.date)+' · '+m.time+' · '+fmt(m.duration)+' · '));
    const badge=element('span','ready '+m.state); badge.append(element('span','dot'),document.createTextNode(labels[m.state]));
    $('meetingInfo').append(badge);
  }
  $('copy').disabled=!m?.timeline.length;
  $('words').textContent=m?.timeline.length ? m.timeline.reduce((n,s)=>n+s.text.trim().split(/\s+/).length,0)+' слов':'';
  t.replaceChildren();
  for(const s of m?.timeline || []) {
    const row=element('div','segment');
    row.append(element('span','seg-time',fmt(s.start)),element('div','seg-text',s.text));t.append(row);
  }
  if(!t.children.length) {
    const empty=element('div','empty');
    const message=element('div','');
    message.append(element('strong','',state.paused?'Запись приостановлена':state.recording?'Идёт запись встречи':
      state.processing?'Транскрибируется':'Транскрипция'),
      document.createTextNode(state.recording||state.processing?'Готовые реплики появятся здесь.':
        m?'Для этой встречи нет расшифровки.':'Начните запись или выберите встречу слева.'));
    empty.append(message);t.append(empty);
  }
  t.scrollTop=follow?t.scrollHeight:top;
  $('openFile').disabled=!m?.files.length;
  $('filename').textContent=m?.files.join(' · ') || 'Файлы появятся после начала записи';
}
function controls() {
  $('recording').classList.toggle('is-recording',!!state.recording&&!state.paused);
  $('recording').classList.toggle('is-paused',!!state.paused);
  $('start').innerHTML=state.recording?'<span class="stop-square"></span> Стоп':'<span class="rec-dot"></span> Начать запись';
  $('start').disabled=state.stopping||(!state.recording&&state.processing);
  $('pause').disabled=!state.recording||state.stopping;
  $('pauseIcon').innerHTML=state.paused?icons.play:icons.pause;
  $('pauseLabel').textContent=state.paused?'Продолжить запись':'Приостановить запись';
  $('statusTitle').textContent=state.stopping?'Останавливаем запись':state.paused?'Запись приостановлена':
    state.recording?'Идёт запись':state.processing?'Транскрибируется':'Готов к записи';
  $('statusSub').textContent=state.notice||state.engine||(state.recording?'Загрузка модели…':'Новая встреча');
  $('timer').textContent=elapsed(state.duration||0);
}
async function refresh() {
  try {
    const next=await api.snapshot(), old=state.current;
    state=next;
    controls();
    if(next.revision!==revision) {
      meetings=await api.history(); revision=next.revision;
      if(next.current && next.current!==old) selected=next.current;
      if(!selected) selected=meetings[0]?.id;
      render();
    }
  } catch(error) {
    $('statusSub').textContent=String(error);
  }
  setTimeout(refresh,250);
}
$('search').oninput=renderHistory;
$('start').disabled=true;
$('start').onclick=()=>api.start_stop();
$('pause').onclick=()=>api.toggle_pause();
$('copy').onclick=async()=>{
  const text=meetings.find(m=>m.id===selected)?.timeline.map(s=>s.text).join('\n\n');
  if(!text)return;
  try { await navigator.clipboard.writeText(text); }
  catch {
    const field=element('textarea','');field.value=text;document.body.append(field);
    field.select();const ok=document.execCommand('copy');field.remove();
    if(!ok){toast('Не удалось скопировать');return;}
  }
  toast('Транскрипция скопирована');
};
$('openFile').onclick=()=>api.open_folder(selected);
window.addEventListener('pywebviewready',async()=>{
  api=window.pywebview.api;
  const settings=await api.settings();
  setTheme(settings.theme);
  $('storagePath').textContent=settings.folder;
  $('openSettings').disabled=false;
  refresh();
});
