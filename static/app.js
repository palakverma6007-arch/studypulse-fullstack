"use strict";

// Data from the API is always rendered as text or DOM attributes, never HTML.
const $ = id => document.getElementById(id);
const state = { tasks: [], sessions: [], dashboard: null, view: "dashboard", loadId: 0, plannerMode: "list", weekOffset: 0 };
const priorities = { High: 0, Normal: 1, Low: 2 };

function element(tag, className, text) {
  const n = document.createElement(tag);
  if (className) n.className = className;
  if (text !== undefined) n.textContent = String(text);
  return n;
}
function action(text, label, callback, className = "icon-button") {
  const b = element("button", className, text);
  b.type = "button"; b.setAttribute("aria-label", label); b.title = label;
  b.addEventListener("click", callback);
  return b;
}
function empty(title, detail, callback, buttonLabel) {
  const box = element("div", "empty-state");
  box.append(element("strong", "", title), element("span", "", detail));
  if (callback) {
    box.append(element("br"), action(buttonLabel, buttonLabel, callback, "button secondary"));
  }
  return box;
}
function formatTime(minutes) {
  if (!minutes) return "0m";
  const h = Math.floor(minutes / 60), m = minutes % 60;
  return h ? h + "h" + (m ? " " + m + "m" : "") : m + "m";
}
function localToday() {
  const now = new Date();
  return [now.getFullYear(), String(now.getMonth()+1).padStart(2,"0"), String(now.getDate()).padStart(2,"0")].join("-");
}
function readDay(value) { return new Date(value + "T12:00:00"); }
function formatDate(value) {
  if (!value) return "No deadline";
  return new Intl.DateTimeFormat("en", { day:"numeric", month:"short", year:"numeric" }).format(readDay(value));
}
function dateLabel(value) {
  return new Intl.DateTimeFormat("en", { weekday:"long", day:"numeric", month:"long", year:"numeric" }).format(readDay(value));
}
function today() { return state.dashboard?.today || localToday(); }
function isOverdue(task) { return !task.done && !!task.due && task.due < today(); }
function setError(message = "") {
  $("error").textContent = message; $("error").hidden = !message;
}
let noticeTimeout;
function notice(message) {
  clearTimeout(noticeTimeout);
  $("notice").textContent = message;
  $("notice").hidden = false;
  noticeTimeout = setTimeout(() => { $("notice").hidden = true; }, 3500);
}
async function api(path, method="GET", data) {
  const options = {method, headers: {"Accept":"application/json"}};
  if (data !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  let response;
  try { response = await fetch(path, options); }
  catch { throw Error("Cannot reach StudyPulse. Is the local server running?"); }
  let result;
  try { result = await response.json(); }
  catch { throw Error("Unexpected response from StudyPulse."); }
  if (!response.ok) throw Error(result.error || "Request failed.");
  return result;
}
async function refresh() {
  const loadId = ++state.loadId;
  try {
    const [tasks, sessions, dash] = await Promise.all([
      api("/api/tasks"), api("/api/sessions"),
      api("/api/dashboard?days=" + $("range").value),
    ]);
    if (loadId !== state.loadId) return;
    state.tasks = tasks; state.sessions = sessions; state.dashboard = dash;
    setError(""); renderAll();
  } catch (error) {
    if (loadId === state.loadId) setError(error.message);
  }
}
function renderAll() {
  const subjects = [...new Set([...state.tasks.map(t=>t.subject), ...state.sessions.map(s=>s.subject)])].sort();
  const prev = $("subject-filter").value;
  $("subject-filter").replaceChildren(new Option("All subjects","all"));
  $("subject-options").replaceChildren();
  for (const subject of subjects) {
    $("subject-filter").append(new Option(subject,subject));
    $("subject-options").append(new Option(subject));
  }
  $("subject-filter").value = [...$("subject-filter").options].some(o => o.value === prev) ? prev : "all";
  $("nav-pending").textContent = state.dashboard.pending_tasks;
  $("today-label").textContent = dateLabel(today());
  renderDashboard(); renderTasks(); renderSessions(); renderWeek();
}
function renderDashboard() {
  const d = state.dashboard;
  if (!d) return;
  const percent = d.total_tasks ? Math.round(100*d.completed_tasks/d.total_tasks) : 0;
  $("completion-rate").textContent = percent + "%";
  $("progress").max = Math.max(1,d.total_tasks);
  $("progress").value = d.completed_tasks;
  $("completion-detail").textContent = d.total_tasks ? d.completed_tasks + " of " + d.total_tasks + " tasks completed" : "No tasks yet";
  $("pending-metric").textContent = d.pending_tasks;
  $("estimate-metric").textContent = formatTime(d.planned_minutes) + " estimated effort";
  $("completed-metric").textContent = d.completed_tasks;
  $("completed-sub").textContent = percent + "% of all tasks";
  $("overdue-metric").textContent = d.overdue_tasks;
  $("time-metric").textContent = formatTime(d.range_minutes);
  $("streak-metric").textContent = d.streak_days + " day activity streak";
  $("goal-status").textContent = formatTime(d.weekly_minutes)+" / "+formatTime(d.weekly_goal_minutes);
  $("goal-percent").textContent = Math.round(d.weekly_minutes*100/d.weekly_goal_minutes)+"%";
  $("goal-progress").max=d.weekly_goal_minutes;
  $("goal-progress").value=Math.min(d.weekly_minutes,d.weekly_goal_minutes);
  if(document.activeElement!==$("goal-minutes")) $("goal-minutes").value=d.weekly_goal_minutes;
  renderChart(d.daily);
  const active = d.daily.filter(x=>x.minutes>0).length;
  $("chart-summary").textContent = formatTime(d.range_minutes) + " across " + active + " active " + (active===1 ? "day" : "days") + " in this period.";
  const bars = $("subject-bars");
  bars.replaceChildren();
  if (!d.subjects.length) bars.append(empty("No study time logged yet", "Record a study session to see your subject breakdown.", ()=>openSession(), "Log study"));
  for (const s of d.subjects) {
    const row = element("div", "subject-row");
    const progress = element("progress");
    progress.max = d.range_minutes || 1; progress.value = s.minutes;
    progress.setAttribute("aria-label", s.subject + " study time: " + s.minutes + " minutes");
    row.append(element("strong", "",s.subject), element("span","",formatTime(s.minutes)),progress);
    bars.append(row);
  }
  const upcoming = $("upcoming-list");
  upcoming.replaceChildren();
  if (!d.upcoming.length) upcoming.append(empty("You're all caught up", "Add a deadline to give your next study goal some structure.",()=>openTask(),"New task"));
  for (const task of d.upcoming) {
    const date = readDay(task.due);
    const day = element("span","day-badge");
    day.append(element("b","",date.getDate()),element("span","",new Intl.DateTimeFormat("en",{month:"short"}).format(date).toUpperCase()));
    const info = element("div","row-detail");
    info.append(element("strong","",task.title),element("small","",task.subject+" · "+formatTime(task.estimate)));
    const row = element("div","upcoming-row");
    row.append(day,info,element("span","pill "+task.priority,task.priority));
    upcoming.append(row);
  }
}
const NS = "http://www.w3.org/2000/svg";
function svgNode(tag, attrs, text) {
  const node = document.createElementNS(NS,tag);
  for (const [k,v] of Object.entries(attrs || {})) node.setAttribute(k,v);
  if (text !== undefined) node.textContent = text;
  return node;
}
function renderChart(daily) {
  const W = 520, H = 195, top = 12, bottom = 160, left = 36, right = 14;
  const graph = svgNode("svg", {viewBox:"0 0 "+W+" "+H,role:"img",
    "aria-label":"Study minutes by day: " + daily.map(p=>p.date+" "+p.minutes).join(", ")});
  const maxMinutes = Math.max(30,...daily.map(x=>x.minutes));
  const step = Math.ceil(maxMinutes/3/15)*15;
  const scale = step*3;
  for (let i=0;i<=3;i++) {
    const y = bottom-(bottom-top)*i/3;
    graph.append(svgNode("line",{x1:left,y1:y,x2:W-right,y2:y,class:"grid"}));
    graph.append(svgNode("text",{x:left-7,y:y+4,"text-anchor":"end"},i*step));
  }
  const cell = (W-left-right)/daily.length;
  const barW = Math.min(38,Math.max(6,cell*.62));
  daily.forEach((d,i)=>{
    const x = left + cell*i+(cell-barW)/2;
    const height = d.minutes ? Math.max(3,(bottom-top)*d.minutes/scale) : 2;
    const bar = svgNode("rect",{x,y:bottom-height,width:barW,height,rx:3,
      class:"bar"+(d.date===today()?" today":""),opacity:d.minutes?1:.22});
    bar.append(svgNode("title",{},formatDate(d.date)+": "+d.minutes+" minutes"));
    graph.append(bar);
    if (daily.length <= 7 || i%Math.ceil(daily.length/7)===0 || i===daily.length-1) {
      const label = new Intl.DateTimeFormat("en",daily.length<=7?{weekday:"short"}:{day:"numeric",month:"short"}).format(readDay(d.date));
      graph.append(svgNode("text",{x:left+cell*(i+.5),y:bottom+21,"text-anchor":"middle"},label));
    }
  });
  $("chart").replaceChildren(graph);
}
function renderTasks() {
  const q = $("search").value.trim().toLocaleLowerCase(), filter = $("filter").value;
  const subject = $("subject-filter").value, sort = $("sort").value;
  let tasks = state.tasks.filter(t =>
    [t.title,t.subject,t.notes].join(" ").toLocaleLowerCase().includes(q) &&
    (subject==="all" || t.subject===subject) &&
    (filter==="all" || filter==="done"&&t.done || filter==="pending"&&!t.done || filter==="overdue"&&isOverdue(t)));
  const dueCompare = (a,b)=> (a.due||"9999").localeCompare(b.due||"9999");
  tasks.sort((a,b)=> (a.done-b.done) || (
    sort==="recent" ? b.id-a.id : sort==="due" ? dueCompare(a,b) : priorities[a.priority]-priorities[b.priority] || dueCompare(a,b)
  ) || a.id-b.id);
  $("task-count").textContent = tasks.length + " of " + state.tasks.length + " tasks";
  const list = $("task-list"); list.replaceChildren();
  if (!tasks.length) list.append(empty("No tasks to show", "Create a task or change the filters.",()=>openTask(),"New task"));
  for (const task of tasks) {
    const row = element("article","task-row"+(task.done?" done":""));
    const main = element("div","task-main");
    const checkbox = element("input"); checkbox.type="checkbox"; checkbox.checked=!!task.done;
    checkbox.setAttribute("aria-label",(task.done?"Mark open: ":"Complete: ")+task.title);
    checkbox.addEventListener("change", async ()=>{
      checkbox.disabled=true;
      try {
        await api("/api/tasks/"+task.id,"PATCH",{done:checkbox.checked});
        notice(checkbox.checked?"Task completed.":"Task reopened.");
        await refresh();
      } catch(e){checkbox.checked=!!task.done;setError(e.message);}finally{checkbox.disabled=false;}
    });
    const info = element("div","row-detail");
    info.append(element("strong","task-title",task.title),element("small","",task.subject));
    if (task.notes) info.append(element("span","task-notes",task.notes));
    main.append(checkbox,info);
    const meta = element("div","task-meta");
    meta.append(element("span","",formatDate(task.due)),element("span","",formatTime(task.estimate)+" estimated"));
    if(isOverdue(task)) meta.append(element("span","pill overdue","Overdue"));
    const priority = element("div","task-priority"); priority.append(element("span","pill "+task.priority,task.priority));
    const actions = element("div","row-actions");
    actions.append(action("◷","Log study for "+task.title,()=>openSession({task})),
      action("✎","Edit "+task.title,()=>openTask(task)),
      action("×","Remove "+task.title,()=>confirmRemove("/api/tasks/"+task.id,"Remove this task?",task.title+" will be removed. Previously recorded study time will remain.", "Task removed."),"icon-button remove"));
    row.append(main,meta,priority,actions); list.append(row);
  }
}
function renderSessions() {
  const q = $("session-search").value.trim().toLocaleLowerCase();
  const items = state.sessions.filter(s=>[s.subject,s.task_title,s.notes].join(" ").toLocaleLowerCase().includes(q));
  const total = state.sessions.reduce((sum,s)=>sum+s.minutes,0);
  $("session-total").textContent = state.sessions.length;
  $("session-time").textContent = formatTime(total);
  $("session-average").textContent = state.sessions.length ? Math.round(total/state.sessions.length)+"m" : "0m";
  const list = $("session-list"); list.replaceChildren();
  if(!items.length) list.append(empty("No study sessions to show","Log your first study session or adjust the search.",()=>openSession(),"Log study"));
  for(const s of items){
    const row = element("article","session-row"), info=element("div","row-detail");
    info.append(element("strong","",s.subject));
    if(s.task_title) info.append(element("small","",s.task_title));
    if(s.notes) info.append(element("span","task-notes",s.notes));
    row.append(info,element("span","task-meta",formatDate(s.day)),element("span","pill neutral",formatTime(s.minutes)),
      action("×","Remove study session for "+s.subject,()=>confirmRemove("/api/sessions/"+s.id,"Remove this session?","This will subtract "+formatTime(s.minutes)+" from your study analytics.","Session removed."),"icon-button remove"));
    list.append(row);
  }
}
function isoDay(date) {
  return [date.getFullYear(), String(date.getMonth()+1).padStart(2,"0"), String(date.getDate()).padStart(2,"0")].join("-");
}
function setPlannerMode(mode){
  state.plannerMode=mode;
  $("planner-board").hidden=mode!=="board"; $("planner-list").hidden=mode!=="list";
  document.querySelectorAll("[data-mode]").forEach(button=>{
    const active=button.dataset.mode===mode;
    button.classList.toggle("active",active);button.setAttribute("aria-pressed",String(active));
  });
  if(mode==="board")renderWeek();
}
function weekTask(task){
  const item=element("button","week-task "+task.priority+(task.done?" done":""));
  item.type="button";
  item.setAttribute("aria-label","Edit scheduled task "+task.title);
  item.append(element("strong","",task.title),element("small","",task.subject+" · "+formatTime(task.estimate)));
  item.addEventListener("click",()=>openTask(task));return item;
}
function renderWeek(){
  const first=readDay(today());
  first.setDate(first.getDate()-((first.getDay()+6)%7)+state.weekOffset*7);
  const last=new Date(first);last.setDate(first.getDate()+6);
  $("week-label").textContent=formatDate(isoDay(first))+" – "+formatDate(isoDay(last));
  const board=$("week-board");board.replaceChildren();
  for(let offset=0;offset<7;offset++){
    const day=new Date(first);day.setDate(first.getDate()+offset);
    const value=isoDay(day);
    const tasks=state.tasks.filter(task=>task.due===value);
    const lane=element("section","week-day"+(value===today()?" today":""));
    lane.setAttribute("aria-label",dateLabel(value));
    const header=element("div","week-day-header");
    const dayNumber=element("div");
    dayNumber.append(element("span","week-day-label",new Intl.DateTimeFormat("en",{weekday:"short"}).format(day)),
      element("strong","",day.getDate()));
    header.append(dayNumber,element("span","week-day-load",formatTime(tasks.filter(t=>!t.done).reduce((sum,t)=>sum+t.estimate,0))));
    lane.append(header);
    for(const task of tasks)lane.append(weekTask(task));
    lane.append(action("+ Task","Add task on "+formatDate(value),()=>openTask(undefined,value),"week-add"));
    board.append(lane);
  }
  const backlog=$("backlog-tasks");backlog.replaceChildren();
  const undated=state.tasks.filter(t=>!t.due&&!t.done);
  if(!undated.length)backlog.append(element("p","muted","No undated tasks."));
  else for(const task of undated)backlog.append(weekTask(task));
}
document.querySelectorAll("[data-mode]").forEach(b=>b.addEventListener("click",()=>setPlannerMode(b.dataset.mode)));
$("week-prev").addEventListener("click",()=>{state.weekOffset--;renderWeek();});
$("week-next").addEventListener("click",()=>{state.weekOffset++;renderWeek();});
$("week-today").addEventListener("click",()=>{state.weekOffset=0;renderWeek();});
const views={dashboard:"Overview",planner:"Task planner",sessions:"Study sessions"};
function navigate(view) {
  if(!Object.hasOwn(views,view)) return;
  state.view=view;
  for(const key of Object.keys(views)) $(key).hidden=key!==view;
  document.querySelectorAll("[data-view]").forEach(b=>{
    const active=b.dataset.view===view;
    b.classList.toggle("active",active);
    if(active) b.setAttribute("aria-current","page"); else b.removeAttribute("aria-current");
  });
  $("breadcrumb").textContent=views[view];
  window.scrollTo({top:0,behavior:"instant"});
}
document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>navigate(b.dataset.view)));
document.querySelectorAll("[data-nav]").forEach(b=>b.addEventListener("click",()=>navigate(b.dataset.nav)));
document.querySelectorAll("[data-close]").forEach(b=>b.addEventListener("click",() => $(b.dataset.close).close()));
["search","session-search"].forEach(id=>$(id).addEventListener("input",id==="search"?renderTasks:renderSessions));
["filter","subject-filter","sort"].forEach(id=>$(id).addEventListener("change",renderTasks));
$("range").addEventListener("change",refresh);
$("goal-form").addEventListener("submit",async e=>{
  e.preventDefault();const button=e.submitter;button.disabled=true;
  try{
    await api("/api/settings","PATCH",{weekly_goal_minutes:Number($("goal-minutes").value)});
    notice("Weekly study goal updated.");await refresh();
  }catch(error){setError(error.message);}finally{button.disabled=false;}
});
$("clear-filters").addEventListener("click",()=>{$("search").value="";$("filter").value="all";$("subject-filter").value="all";$("sort").value="priority";renderTasks();});
function openTask(task, initialDue="") {
  $("task-form").reset();
  $("task-error").textContent="";
  $("task-id").value=task?.id||"";
  $("title").value=task?.title||"";
  $("subject").value=task?.subject||"";
  $("due").value=task?.due||initialDue;
  $("priority").value=task?.priority||"Normal";
  $("estimate").value=task?.estimate||30;
  $("notes").value=task?.notes||"";
  $("task-dialog-title").textContent=task?"Edit task":"Create task";
  $("save-task").textContent=task?"Save changes":"Save task";
  $("task-dialog").showModal(); $("title").focus();
}
$("add-task-top").addEventListener("click",()=>openTask());
$("task-form").addEventListener("submit",async e=>{
  e.preventDefault(); $("task-error").textContent="";
  const id=$("task-id").value, button=e.submitter;
  button.disabled=true;
  try {
    await api(id?"/api/tasks/"+id:"/api/tasks",id?"PATCH":"POST",{
      title:$("title").value,subject:$("subject").value,due:$("due").value,
      priority:$("priority").value,estimate:Number($("estimate").value),notes:$("notes").value,
    });
    $("task-dialog").close(); notice(id?"Task updated.":"Task added.");
    await refresh();
  }catch(error){$("task-error").textContent=error.message;}finally{button.disabled=false;}
});
let sessionFromTimer=false;
function updateSessionLink(){
  const task=state.tasks.find(t=>String(t.id)===$("session-task").value);
  $("session-subject").disabled=!!task;
  if(task) $("session-subject").value=task.subject;
}
function openSession({task, minutes, fromTimer=false}={}) {
  $("session-form").reset(); $("session-error").textContent="";
  sessionFromTimer=fromTimer;
  $("session-task").replaceChildren(new Option("No linked task",""));
  for(const item of state.tasks) $("session-task").append(new Option(item.title+" ("+item.subject+")",item.id));
  $("session-task").value=task?.id||"";
  $("session-subject").value=task?.subject||"";
  $("session-day").value=today(); $("session-day").max=today();
  $("session-minutes").value=minutes||25;
  updateSessionLink();
  $("session-dialog").showModal();
  $("session-task").focus();
}
$("log-session-top").addEventListener("click",()=>openSession());
$("log-session-list").addEventListener("click",()=>openSession());
$("session-task").addEventListener("change",updateSessionLink);
$("session-form").addEventListener("submit",async e=>{
  e.preventDefault(); $("session-error").textContent="";
  const button=e.submitter; button.disabled=true;
  try {
    await api("/api/sessions","POST",{
      task_id:$("session-task").value?Number($("session-task").value):null,
      subject:$("session-subject").value,day:$("session-day").value,
      minutes:Number($("session-minutes").value),notes:$("session-notes").value,
    });
    $("session-dialog").close(); if(sessionFromTimer) resetTimer();
    notice("Study session saved."); await refresh();
  }catch(error){$("session-error").textContent=error.message;}finally{button.disabled=false;}
});
function confirmAction(title,description,buttonLabel,handler){
  const modal=$("confirm-dialog");
  modal.returnValue="cancel"; $("confirm-title").textContent=title; $("confirm-text").textContent=description;
  $("confirm-action").textContent=buttonLabel;
  modal.addEventListener("close",async()=>{
    if(modal.returnValue!=="delete")return;
    try{await handler();await refresh();}
    catch(error){setError(error.message);}
  },{once:true});
  modal.showModal();
}
function confirmRemove(path,title,description,message){
  confirmAction(title,description,"Remove",async()=>{await api(path,"DELETE");notice(message);});
}
$("restore-button").addEventListener("click",()=>$("restore-file").click());
$("restore-file").addEventListener("change",async ()=>{
  const file=$("restore-file").files[0]; $("restore-file").value="";
  if(!file)return;
  try{
    if(file.size>8*1024*1024)throw Error("Backup file must be smaller than 8 MB.");
    const backup=JSON.parse(await file.text());
    if(!backup||backup.version!==1||!Array.isArray(backup.tasks)||!Array.isArray(backup.sessions)){
      throw Error("Choose a valid StudyPulse version 1 backup.");
    }
    confirmAction("Replace this workspace?",
      "This restores "+backup.tasks.length+" tasks and "+backup.sessions.length+
      " study sessions, replacing all current records. Download a backup first if you wish to keep the current workspace.",
      "Replace workspace",async()=>{
        const result=await api("/api/restore","POST",{confirm:"replace",backup});
        notice("Restored "+result.restored_tasks+" tasks and "+result.restored_sessions+" sessions.");
      });
  }catch(error){setError(error instanceof SyntaxError?"Backup file is not valid JSON.":error.message);}
});

// Wall-clock timer, preserved across refreshes; no server requests until user logs it.
let timer={elapsed:0, startedAt:null};
try{
  const stored=JSON.parse(localStorage.getItem("studypulse.timer.v2")||"null");
  if(stored&&Number.isFinite(stored.elapsed)&&stored.elapsed>=0&&
     (stored.startedAt===null||Number.isFinite(stored.startedAt))) timer=stored;
}catch{/* Private-mode localStorage may be unavailable. */}
function timerSeconds(){return Math.max(0,Math.floor((timer.elapsed+(timer.startedAt===null?0:Math.max(0,Date.now()-timer.startedAt)))/1000));}
function persistTimer(){try{localStorage.setItem("studypulse.timer.v2",JSON.stringify(timer));}catch{/* still works for current page */}}
function updateTimer(){
  const s=timerSeconds(), h=Math.floor(s/3600), m=Math.floor(s/60)%60, pad=n=>String(n).padStart(2,"0");
  $("timer-display").textContent=(h?pad(h)+":":"")+pad(m)+":"+pad(s%60);
  $("timer-toggle").textContent=timer.startedAt===null?(timer.elapsed>0?"Resume":"Start"):"Pause";
  $("timer-save").disabled=s<60;
  $("timer-reset").disabled=timer.elapsed===0&&timer.startedAt===null;
}
function resetTimer(){timer={elapsed:0,startedAt:null};persistTimer();updateTimer();}
$("timer-toggle").addEventListener("click",()=>{
  if(timer.startedAt===null)timer.startedAt=Date.now();
  else{timer.elapsed+=Math.max(0,Date.now()-timer.startedAt);timer.startedAt=null;}
  persistTimer();updateTimer();
});
$("timer-reset").addEventListener("click", resetTimer);
$("timer-save").addEventListener("click",()=>openSession({minutes:Math.min(720,Math.max(1,Math.floor(timerSeconds()/60))),fromTimer:true}));
setInterval(updateTimer,1000); updateTimer();
refresh();
