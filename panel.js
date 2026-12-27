// Obrázky jsou veřejné ikony od Riotu, posílá se jen jejich název. Bez internetu místo nich zůstane text.
window.Icons=(()=>{
  const CDN="https://ddragon.leagueoflegends.com",broken=new Set,listeners=[];
  const load=(k,d)=>{try{return JSON.parse(localStorage[k])}catch{return d}},save=(k,v)=>{try{localStorage[k]=JSON.stringify(v)}catch{}};
  let names=load("sampioni",{});
  const api={version:null,changed:f=>listeners.push(f),
    pic(kind,id,name){name=tr(name);
      const box=document.createElement("span");box.className="pic";box.title=name;const url=`${CDN}/cdn/${api.version}/img/${kind}/${id}.png`;
      const text=()=>box.replaceChildren(name.slice(0,kind==="item"?4:5));
      if(!api.version||!id||broken.has(url)){text();return box}
      const img=document.createElement("img");img.alt=name;img.src=url;img.onerror=()=>{broken.add(url);text()};box.append(img);return box},
    // Historie zná jen jméno (Lee Sin), obrázek potřebuje klíč (LeeSin)
    // Velký obrázek championa na pozadí hlavičky. Když chybí, zůstane jen barva.
    art(box,name){box.dataset.art=name;const id=names[name];if(!id)return;const url=`${CDN}/cdn/img/champion/splash/${id}_0.jpg`,img=new Image;
      img.onload=()=>{box.style.backgroundImage=`url("${url}")`;box.classList.add("on")};img.src=url},
    face(name){const box=api.pic("champion",names[name],name);box.dataset.face=name;return box}};
  try{api.version=localStorage.ddragon||null}catch{}
  const refresh=()=>{for(const f of document.querySelectorAll("[data-face]"))f.replaceWith(Object.assign(api.face(f.dataset.face),{className:f.className}));for(const a of document.querySelectorAll("[data-art]:not(.on)"))api.art(a,a.dataset.art);listeners.forEach(f=>f())};
  fetch(CDN+"/api/versions.json").then(r=>r.json()).then(async v=>{
    const fresh=v[0]!==api.version;api.version=v[0];try{localStorage.ddragon=v[0]}catch{}
    if(fresh||!Object.keys(names).length){const d=await(await fetch(`${CDN}/cdn/${v[0]}/data/en_US/champion.json`)).json();
      names=Object.fromEntries(Object.values(d.data).map(c=>[c.name,c.id]));save("sampioni",names);refresh()}}).catch(()=>{});
  return api;
})();
// Levý panel: záložky, zapínání overlaye a hlídání nových dat
window.Panel=(()=>{
  const TABS=[["domu",tr("Domů")],["tahak",tr("Tahák")],["vyvoj",tr("Vývoj")],["smrti",tr("Smrti")],["hry",tr("Hry")],["rozcvicka",tr("Rozcvička")],["nastaveni",tr("Nastavení")]];
  const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
  const home=location.pathname==="/",recap=location.pathname.startsWith("/souhrn/");
  let dirty=false,first=null,state=null,still=0;

  const side=el("header"),nav=el("nav"),box=el("div","overlay");side.id="panel";nav.setAttribute("aria-label",tr("Části aplikace"));
  const ICONS={zive:"M3 12h4l3-8 4 16 3-8h4",souhrn:"M9 4h6v3H9zM15 5h3v15H6V5h3M9 13l2.2 2.2L15.5 11",domu:"M4 11l8-7 8 7v9h-5v-6H9v6H4z",tahak:"M5 4h11l3 3v13H5zM9 10h6M9 14h6",vyvoj:"M4 19h16M5 15l5-5 3 3 6-7",
    smrti:"M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11zM10 8.5l4 4M14 8.5l-4 4",hry:"M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",rozcvicka:"M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    nastaveni:"M4 7h9M17 7h3M4 17h3M11 17h9M15 5a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM9 15a2 2 0 1 0 0 4 2 2 0 0 0 0-4z"};
  const tabLink=(id,name,href)=>{const a=el("a","",name),s=document.createElementNS("http://www.w3.org/2000/svg","svg"),p=document.createElementNS("http://www.w3.org/2000/svg","path");
    s.setAttribute("viewBox","0 0 24 24");s.setAttribute("aria-hidden","true");p.setAttribute("d",ICONS[id]);s.append(p);a.prepend(s);a.href=href;a.dataset.tab=id;nav.append(a)};
  tabLink("zive",tr("Živě"),"/zive");tabLink("souhrn",tr("Po hře"),"/souhrn/");for(const[id,name]of TABS)tabLink(id,name,"/#"+id);
  const text=el("p"),hint=el("p","dim"),main=el("button","main"),demo=el("button"),ready=el("a","",tr("Shrnutí poslední hry je hotové"));
  text.setAttribute("role","status");ready.hidden=true;ready.style.color="#8ec5ff";main.disabled=demo.disabled=true;
  box.append(ready,text,main,demo,hint);side.append(el("strong","",tr("LoL cíle")),nav,box);document.body.prepend(side);

  const show=()=>{
    const tab=home?(TABS.some(t=>t[0]===location.hash.slice(1))?location.hash.slice(1):"domu"):recap?"souhrn":location.pathname==="/zive"?"zive":"smrti";
    for(const a of nav.children)a.dataset.tab===tab?a.setAttribute("aria-current","page"):a.removeAttribute("aria-current");
    if(home){for(const s of document.querySelectorAll("section[data-tab]"))s.hidden=s.dataset.tab!==tab;scrollTo(0,0)}
  };
  addEventListener("hashchange",show);show();
  document.addEventListener("input",e=>{if(e.target.matches("textarea,#settings input"))dirty=true});

  const paint=s=>{
    state=s;const mode=s.rezim,game=mode==="overlay"&&s.stav==="hra";
    main.disabled=demo.disabled=false;
    text.className="state "+(game||mode==="ukazka"?"on":mode?"ready":"");text.textContent=mode==="ukazka"?tr("Běží ukázka s vymyšlenou hrou"):game?tr("Hra běží. ")+s.nahrava:mode==="overlay"?tr("Čeká na hru"):tr("Sledování hry je vypnuté");
    main.textContent=mode==="ukazka"?tr("Ukončit ukázku"):mode?tr("Vypnout sledování hry"):tr("Zapnout sledování hry");
    main.classList.toggle("main",!mode);
    demo.textContent=tr("Pustit ukázku");demo.hidden=mode==="ukazka"||game;
    hint.textContent=mode?tr("Běží dál, i když okno zavřeš. Vypneš ho i přes Ctrl+Shift+F11."):tr("S další hrou se zapne sám.");
  };
  const poll=async()=>{
    let s;
    try{const r=await fetch("/api/stav");if(!r.ok)throw 0;s=await r.json()}
    catch{main.disabled=demo.disabled=true;text.textContent=tr("Aplikace neběží.");hint.textContent=tr("Zavři okno a pusť ji znovu ikonou LoL cíle.");return}
    if(!("rezim"in s))return;
    paint(s);
    // Začala hra: okno se jednou samo přepne na obrazovku Živě. Pak si můžeš přejít kamkoli.
    if(s.stav!=="hra"){sessionStorage.removeItem("zive");sessionStorage.removeItem("zpet")}
    // Na shrnutí poslal okno jen restart a hra běží dál: po pár vteřinách zpátky na Živě.
    else if(recap&&sessionStorage.zpet&&!dirty&&++still>=4){sessionStorage.removeItem("zpet");location.href="/zive";return}
    else if(!sessionStorage.zive){sessionStorage.zive=1;if(location.pathname!=="/zive"&&!dirty){location.href="/zive";return}}
    if(!first){first=s;return}
    // Po hře se okno samo přepne na shrnutí. To se pak doplní, až jsou přečtené klipy a stažený damage.
    const played=s.verze[0]!==first.verze[0]||s.verze[1]!==first.verze[1],analysed=s.rozbor&&s.rozboru!==first.rozboru;
    if(played||analysed){
      const url=played?"/souhrn/":`/souhrn/${s.rozbor}/`;
      if(played&&!dirty&&location.pathname==="/zive")sessionStorage.zpet=1;
      if(dirty||!played&&!recap){ready.href=url;ready.hidden=false}else if(recap&&location.pathname===url)location.reload();else location.href=url;
    }else if((home||recap)&&!dirty&&String(s.verze)!==String(first.verze))location.reload();
  };
  const set=async mode=>{main.disabled=demo.disabled=true;
    try{await fetch("/api/overlay",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({rezim:mode})})}catch{}
    poll()};
  main.onclick=()=>set(state.rezim?null:"overlay");demo.onclick=()=>set("ukazka");
  poll();setInterval(poll,2000);
  return{clean:()=>dirty=false,playing:()=>state&&state.rezim==="overlay"&&state.stav==="hra"};
})();
