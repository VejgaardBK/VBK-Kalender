/* Read-only connection to Badminton Aalborg. No DB credentials or write calls. */
(function(root){
  "use strict";
  const schema="badminton-aalborg-public-v1";
  const allowedTargets=["Alle","Ungdom","U9","U11","U13","U15","U17","U19","Senior","Motionister"];
  const ages=allowedTargets.filter(x=>/^U\d/.test(x));
  const types={"Stævne":"Stævne","Holdkamp":"Holdkamp","Træningslejr":"Træningslejr","Fællestræning":"Fællestræning","Socialt arrangement":"Socialt","Møde":"Møde","Andet":"Andet"};
  const str=v=>typeof v==="string"?v.trim():"";
  function date(v){
    if(!/^\d{4}-\d{2}-\d{2}$/.test(v))return false;
    const d=new Date(v+"T00:00:00Z");
    return !isNaN(d)&&d.toISOString().slice(0,10)===v;
  }
  function time(v){return /^([01]\d|2[0-3]):[0-5]\d$/.test(v)?v:""}
  function url(v){try{let u=new URL(v);return ["https:","http:"].includes(u.protocol)?u.href:""}catch{return ""}}
  function sourceURL(v){
    if(!/^https:\/\/script\.google\.com\/macros\/s\/[A-Za-z0-9_-]+\/exec$/.test(v))throw Error("Ugyldig webapp-adresse.");
    return v;
  }
  function normalize(payload,baseUrl){
    if(!payload||payload.schema!==schema||!Array.isArray(payload.events))throw Error("Datakilden svarer ikke med det forventede årshjul.");
    const seen=new Set(), out=[];
    for(const r of payload.events){
      if(!r||typeof r!=="object")throw Error("Ugyldig række i årshjulet.");
      const id=str(r.id), start=str(r.start), end=str(r.end)||start, deadline=str(r.deadline);
      if(!/^[A-Za-z0-9_-]{1,120}$/.test(id)||seen.has(id)||!str(r.name)||!str(r.club)||!date(start)||!date(end)||end<start||(deadline&&!date(deadline))||!["Aktiv","Aflyst"].includes(r.status))throw Error("Årshjulet indeholder en ugyldig eller dobbelt post.");
      seen.add(id);
      const targets=[...new Set(str(r.target).split(/[,;·]/).map(s=>s.trim()).filter(x=>allowedTargets.includes(x)))];
      if(!targets.length)throw Error("Arrangement mangler en gyldig målgruppe.");
      const audiences=targets.includes("Alle")?["Alle i klubben"]:[...(targets.some(x=>x==="Ungdom"||ages.includes(x))?["Ungdom"]:[]),...(targets.includes("Senior")?["Senior"]:[]),...(targets.includes("Motionister")?["Motionister"]:[])];
      out.push({id:"network-"+id,title:str(r.name),organizer:str(r.club),category:types[r.type]||"Andet",audiences,networkTargets:targets,start,end,time:time(str(r.startTime)),endTime:time(str(r.endTime)),deadline,place:str(r.place),notes:str(r.description),url:url(str(r.link)),networkUrl:baseUrl+"?event="+encodeURIComponent(id),source:"Badminton Aalborg · fælles årshjul",external:true,cancelled:r.status==="Aflyst"});
    }
    return out;
  }
  function ageMatch(e,a){return !!e.networkTargets?.some(t=>t==="Alle"||t==="Ungdom"||t===a)}
  function invitationKey(v){
    try{const u=new URL(v);return u.hostname==="badmintonplayer.dk"&&/\/Turnering\/VisInvitation\/?$/i.test(u.pathname)&&/^#\d+$/.test(u.hash)?u.hash:""}catch{return ""}
  }
  function combine(base,external){
    const out=base.map(e=>({...e,bp:true}));
    for(const e of external){
      const key=invitationKey(e.url);
      const matches=key?out.filter(b=>b.bp&&!b.external&&invitationKey(b.url)===key&&b.start===e.start&&b.end===e.end):[];
      if(matches.length===1){
        const b=matches[0];
        out[out.indexOf(b)]={...b,...e,id:e.id,bp:true,classes:b.classes||[],audiences:[...new Set([...b.audiences,...e.audiences])],registrationUrl:b.registrationUrl,source:"BadmintonPlayer · Badminton Aalborg",notes:[e.notes,b.notes].filter(Boolean).join("\n")};
      }else out.push(e);
    }
    return out;
  }
  async function getJSON(endpoint,timeout=12000){
    const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),timeout);
    try{const response=await fetch(endpoint,{cache:"no-store",credentials:"omit",referrerPolicy:"no-referrer",signal:abort.signal});if(!response.ok)throw Error("Datakilde utilgængelig.");return await response.json()}
    finally{clearTimeout(timer)}
  }
  // Google's documented JSONP alternative to cross-origin ContentService JSON.
  // Used only for the configured, trusted public Apps Script endpoint.
  function getJSONP(endpoint){
    return new Promise((resolve,reject)=>{
      const callback="vbkFeed_"+Array.from(crypto.getRandomValues(new Uint8Array(12)),n=>n.toString(16).padStart(2,"0")).join("");
      const script=document.createElement("script");let timer;
      function cleanup(){clearTimeout(timer);script.remove();delete root[callback]}
      root[callback]=data=>{cleanup();resolve(data)};
      script.onerror=()=>{cleanup();reject(Error("Årshjulet kunne ikke indlæses."))};
      timer=setTimeout(()=>{cleanup();reject(Error("Årshjulet svarer ikke."))},12000);
      script.referrerPolicy="no-referrer";script.src=endpoint+"&callback="+callback;document.head.append(script);
    });
  }
  async function load(){
    const config=await getJSON("./aarshjul-config.json");
    if(!config.url)return {configured:false,events:[]};
    const base=sourceURL(config.url), endpoint=base+"?format=vbk-json";
    let payload;
    try{payload=await getJSON(endpoint)}catch{payload=await getJSONP(endpoint)}
    return {configured:true,events:normalize(payload,base)};
  }
  const api={normalize,ageMatch,combine,load,sourceURL};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.VBKNetwork=api;
})(typeof window!=="undefined"?window:globalThis);
