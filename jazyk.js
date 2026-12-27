// Jazyk stránek. Texty jsou v kódu česky, anglické znění k nim je v en.json. Slovník sem doplní web.py, v češtině je prázdný.
const WORDS=/*WORDS*/null;
const EN=!!WORDS,LOCALE=EN?"en-GB":"cs";
// tr("Uloženo") nebo tr`Zabil tě ${kdo}`. V en.json jsou místo hodnot {0}, {1}…
const tr=(text,...values)=>{const key=typeof text==="string"?text:text.reduce((a,part,i)=>`${a}{${i-1}}${part}`),found=EN&&Object.hasOwn(WORDS,key)?WORDS[key]:key;
  return values.length?found.replace(/\{(\d)\}/g,(_,i)=>values[i]):found};
// Tři české tvary (hra, hry, her), v en.json pod "hra|hry|her" dva anglické
const plural=(n,a,b,c)=>{if(!EN)return n===1?a:n>1&&n<5?b:c;const[one,many]=tr(`${a}|${b}|${c}`).split("|");return n===1?one:many};
const dec=text=>EN?text:text.replace(".",",");
const thousands=n=>String(n).replace(/\B(?=(\d{3})+$)/g,EN?",":"\u00a0");
const percent=v=>v+(EN?"%":" %");
const day=s=>new Date(s*1000).toLocaleDateString(LOCALE,{day:"numeric",month:EN?"short":"numeric"});
const when=(s,long)=>new Date(s*1000).toLocaleString(LOCALE,long?{dateStyle:"long",timeStyle:"short"}:{day:"numeric",month:EN?"short":"numeric",hour:"numeric",minute:"2-digit"});
// Texty napsané přímo v HTML
if(EN){
  document.documentElement.lang="en";document.title=tr(document.title);
  const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  while(walk.nextNode()){const n=walk.currentNode,text=n.data.trim();if(text)n.data=n.data.replace(text,()=>tr(text))}
  for(const name of["aria-label","placeholder","title"])for(const e of document.querySelectorAll(`[${name}]`))e.setAttribute(name,tr(e.getAttribute(name)));
}
