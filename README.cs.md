# LoL cíle

[English](README.md)

Malé okno přes hru, které ukazuje, jak plníš vlastní cíle: CS za minutu, smrti do 10. minuty,
smrti celkem a vision za minutu. Po třech uložených hrách přidá i tvůj průměr z posledních deseti.
V jednom okně k tomu máš rozbory smrtí, grafy, tahák do champ selectu a nastavení.

Appka umí česky a anglicky. Řídí se jazykem Windows, změníš ho v **Nastavení → Jazyk**.

## Spuštění
Pusť `spustit.bat` nebo ikonu **LoL cíle** na ploše. Otevře se okno aplikace a zapne se sledování hry.
Přes hru se nekreslí nic, všechno je v okně na druhém monitoru. Když níž čteš „overlay“, jde o to sledování.

- **Otevřít s League of Legends** (v Nastavení): okno se otevře samo, jakmile zapneš klienta League. Hlídá to
  `hlidac.py`, malý program na pozadí, který startuje s Windows (položka „LoL cile“ v aplikacích po spuštění).
  Samotný Riot Client okno neotevře. Po zrušení volby hlídač skončí a z Windows zmizí.
- **Okno na jiném monitoru než League** (v Nastavení, zapnuté): okno uhne z monitoru, kde běží League, a při hře se
  roztáhne přes celou plochu. Vybírá se hlavní monitor, jinak ten vpravo od hry. Když ho pak přetáhneš, zůstane tam.
- Vlevo dole overlay zapneš, vypneš nebo pustíš ukázku s vymyšlenou hrou (nic neukládá).
- Když okno zavřeš, overlay běží dál. Další spuštění okno zase otevře.
- S vypnutým overlayem a zavřeným oknem se aplikace do několika minut ukončí sama.
- Panel přes hru je vypnutý. Zapneš ho v Nastavení, League pak musí mít režim **Bez okrajů** nebo **V okně**.

| Zkratka | Co dělá |
|---|---|
| Ctrl+Shift+F9 | skrýt / ukázat panel přes hru (když je zapnutý) |
| Ctrl+Shift+F10 | přesouvání panelu myší (druhým stiskem uložíš místo) |
| Ctrl+Shift+F11 | vypnout overlay |

## Při hře: obrazovka Živě
- **Overlay se zapne s každou hrou**, i když jsi ho předtím vypnul nebo appku zavřel. Když ho vypneš během hry, zůstane
  vypnutý do jejího konce.
- **Panel přes hru** jde zapnout v Nastavení, malý nebo velký. Ve výchozím stavu se neukazuje.
- **Okno se na začátku hry samo přepne na Živě.** Nahoře je skóre a goldy obou týmů, pod ním tvoje cíle. V tabulce je
  vlevo tvůj tým a vpravo soupeři, takže protějšky stojí na jednom řádku a mezi nimi je rozdíl v goldech.
  Dole je graf náskoku, tvoje smrti a průběh hry.
- **Goldy v itemech** jsou součet cen všech itemů, které hráč zrovna má (ceník se jednou denně stáhne do `ceny.json`).
  Kolik má kdo goldů v kapse, hra prozrazuje jen u tebe.
- **V ARAMu nejsou pozice.** V tabulce je proto pod goldy rozdíl proti tobě a dole navíc porovnání podle pořadí v goldech.
- **Klikni na spell** soupeře nebo spoluhráče, když ho použije, a začne odpočet. Dalším kliknutím ho zrušíš. Zkratky
  na soupeře fungují taky. Po kliknutí appka hned přepne zpátky do hry.
- Bere jen to, co hra sama ukazuje na tabulce. Ikony se stahují z veřejného serveru Riotu (Data Dragon), nic se tam neposílá.

## Co ještě overlay ukazuje
- **Tempo CS** za posledních 5 minut, vedle průměru za celou hru.
- **Neutracené goldy**, když jich aspoň 1500 držíš déle než 90 sekund. Obojí změníš v Nastavení.
- **Tvoje poznámka k matchupu** prvních 150 sekund hry. Píšeš ji v Taháku nebo v rozboru hry.
- **Rozcvička**: v Practice Tool změří CS v 10. minutě a porovná ho s minulým pokusem a rekordem.

## Damage
Po každé hře appka uloží, kolik damage dal do championů a kolik schytal každý z deseti hráčů. Najdeš to v seznamu her
ve sloupci Damage (kliknutím se rozbalí všichni hráči) a v záložce Vývoj jako damage za minutu.
- **Během hry damage vidět nejde**, League ho nikde neprozrazuje. Appka se po hře zeptá klienta League na tomhle počítači.
- Když klient hned po hře zavřeš, damage se doplní, až ho příště otevřeš. Doplní se i k posledním uloženým hrám.
- Ukládá se do `damage.json`, jen championi a čísla, bez jmen hráčů.

## ARAM a ARAM Mayhem
Overlay ukazuje KDA, účast na zabitích a smrti, k tomu časovač spellů. Na neutracené goldy upozorní, jen když jsi mrtvý
a můžeš nakoupit. Cíle změníš v Nastavení. Když overlay uprostřed hry pustíš znovu, na nahrané smrti naváže.
Hry se ukládají zvlášť (`historie_aram.json`), takže ti nekazí průměry
z Riftu. Najdeš je v záložce Hry, jejich smrti v záložce Smrti po přepnutí na ARAM.

## Časovač spellů soupeřů
Když vidíš, že soupeř použil summoner spell, zmáčkni zkratku a overlay začne odpočítávat.
Appka sama nic nepozná, časovač spouštíš vždycky ty.

| Zkratka | Co dělá |
|---|---|
| Ctrl+Shift+1 až 5 | Flash soupeře na řádku 1 až 5 (když Flash nemá, jeho první spell) |
| Ctrl+Shift+F1 až F5 | druhý spell soupeře na řádku 1 až 5 |

- Druhý stisk stejné zkratky běžící časovač zruší (na překlepy).
- Řádky jsou v pořadí top, jungle, mid, bot, support, stejně jako na tabulce ve hře.
- Zkratky fungují jen během hry, mimo ni je overlay nezabírá.
- Počítá se základní cooldown, v ARAMu zkrácený o tamní +70 haste. Augmenty v Mayhem s ním můžou hýbat dál. Soupeř s Ionian Boots nebo runou Cosmic Insight má spell zpátky dřív.
- Smite se neměří, má nabití.
- Cooldowny se můžou po patchi změnit. Upravíš je v Nastavení.
- Když odpočet doběhne, overlay pípne. Zvuk i celý časovač vypneš v Nastavení.

**Pozor:** tahle funkce je proti pravidlům pro appky k LoL (viz níže). Ve výchozím stavu je vypnutá, zapneš ji v Nastavení na vlastní riziko.

## Build

V **Živě** je pod cíli build pro championa, za kterého hraješ. Řídí se tím, co už máš:

- hotové itemy jsou odškrtnuté, i když do běžného buildu nepatří,
- nabídka vynechá, co už máš nebo co k tomu nejde koupit (třeba dva itemy z Last Whisper),
- rozestavěný item jde dopředu a ukazuje, kolik zbývá doplatit. Zeleně je to, na co už máš goldy,
- když máš aspoň dva itemy na AP, AD nebo tank, jdou dopředu itemy stejného druhu.

Odkud to je a co to neumí:

- Oblíbenost itemů je z veřejného rozhraní OP.GG. Posílá se jen champion, režim a pozice, nic o tobě ani o hře.
- OP.GG neříká, čím pokračují hráči s přesně tvými itemy. Pokračování skládá appka z nejčastějších itemů championa (`navrh.py`).
- Na soupeře to nereaguje a nabízí víc možností, výběr je na tobě.
- ARAM Mayhem vlastní čísla nemá, bere se běžný ARAM a augmenty se nepočítají.
- Stahuje se jednou za den do `buildy.json`, recepty a ceny do `ceny.json`. Bez internetu platí poslední uložené.
- Skupiny itemů, které nejdou mít spolu, jsou opsané z herních dat (`EXCLUSIVE` v `navrh.py`). Po větší změně itemů je potřeba je zkontrolovat.

## Draci

Nahoře v **Živě** jsou pod goldy draci obou týmů i s druhem, na čtyřech místech do soulu. Elder je navíc.

## Drak, baron a wardy

Vpravo nahoře v **Živě** se odpočítává další drak a co přijde do jámy barona (gruby, herald, baron).

- Minutu předem se rámeček rozsvítí a appka dvakrát pípne. Když má někdo tři draky, je u toho „soul pro vás“ nebo „soul pro soupeře“.
- Počítá se z toho, kdy objektiv padl. Časy jsou v `objektivy.py` a platí pro sezónu 2026. Když něco padne dřív, než podle nich
  mohlo, změnil je patch a odpočet se radši schová.
- **Wardy:** když ti tři minuty neroste vision, zvýrazní se u cílů a jednou se ozve hlubší tón. Vidíš u toho, jestli máš control
  ward. Kolik wardů máš v trinketu, hra neprozrazuje.
- Zvuky, předstih i počet minut změníš v Nastavení. V ARAMu se nic z toho neukazuje.

## Po hře

Jakmile hra skončí, okno se samo přepne na shrnutí (záložka **Po hře**, adresa `/souhrn/`):

- co se povedlo, co tě stálo nejvíc a jedna věc na příště,
- kdy jsi umíral a kdo tě zabil, kliknutím se otevře klip,
- tvoje čísla proti cíli a proti průměru předchozích her stejného režimu,
- damage tvého týmu, jakmile ho appka stáhne z klienta League.

Důvody smrtí se zpřesní, až se přečtou klipy. Ke starším hrám se dostaneš tlačítkem Předchozí hra nebo kliknutím na hru v seznamu.
Texty a pravidla jsou v `recap.py`. Obrázky championů jsou veřejné obrázky od Riotu, posílá se jen jméno championa.

## Rozbor smrtí po hře
Během hry appka nahrává okno League a u každé tvojí smrti uloží klip: 15 sekund před ní a 2 po ní.
Po zápase se v okně sám otevře rozbor. U každé smrti na ní najdeš klip, zvětšenou minimapu
a po sekundách, kolik živých soupeřů bylo na mapě vidět.

- Vlevo je seznam smrtí. Přepínáš mezi nimi kliknutím nebo šipkami, mezerník pustí klip.
- Důvod smrti appka navrhne sama: přesila, smrt hned po návratu, gank, nepoužitý Flash, stejný soupeř, chybějící warding a další.
  Pod klipem je vypsané, z čeho návrh vychází. Kliknutím nebo číslem na klávesnici ho potvrdíš nebo vybereš jiný. Druhý stisk důvod zruší.
- Jestli jsi měl volný Flash, se čte z ikon D a F v klipu, až po hře. Jen tvoje lišta, soupeřovy spelly z obrazu nepozná.
  Počítá s výchozí velikostí herního rozhraní. Když si obrázkem není jistá, nenapíše o spellu nic.
- Pravidla návrhů jsou v `reasons.py`, čtení ikon v `spells.py`.
- Křížek na minimapě je odhad, kde jsi umřel: střed kamery v okamžiku smrti. Když ses díval jinam, nesedí.
  Kliknutím do minimapy ho opravíš.
- Vpravo si napíšeš poznámku k matchupu (na Riftu).

Podrobnosti:

- Nahrává se jen obsah okna hry, ne obrazovka. Jiná okna ani to, co děláš po alt-tabu, v klipu nejsou.
- Během hry se z obrazu nic nečte a nic navíc se neukazuje. V overlayi je jen řádek „● nahrávám smrti“.
- Klipy jsou ve složce `rozbory`, každá hra má vlastní podsložku. Zůstává posledních 20 her, starší se mažou.
- Potřebuje `ffmpeg` v PATH. Bez něj overlay běží dál, jen nenahrává.
- Vypneš to v Nastavení.
- Když ve zvětšeném výřezu není celá minimapa, uprav v Nastavení její velikost, případně zaškrtni, že ji máš vlevo.
  Rozbor se při otevření přepočítá.

## Záložky v okně
- **Domů**: cíle z posledních deseti her zvlášť pro ARAM a Summoner's Rift a šest posledních her s odkazem na rozbor.
- **Tahák**: vyber svého championa a soupeře, uvidíš svoje výsledky v matchupu a poznámku.
  Championy zadáváš ručně, appka champ select nečte.
- **Vývoj**: grafy posledních 30 her s čárou cíle. Vývoj, Smrti a Hry mají společný přepínač Rift / ARAM.
- **Smrti**: mapa míst, důvody a kdo tě zabíjí nejčastěji, z her, ke kterým máš ještě klipy (posledních 20).
- **Hry**: tabulky posledních her a championů.
- **Rozcvička**: výsledky z Practice Tool.
- **Nastavení**: cíle, vzhled overlaye, nahrávání, časovač. Změny platí hned, během hry až po ní.

## Jak to funguje
- `app.py` drží okno a pouští `overlay.py`. Okno je Edge bez lišt s vlastním profilem (`%LOCALAPPDATA%\LoL-cile`),
  neplete se do tvého prohlížení. Bez Edge se otevře běžný prohlížeč.
- Stránky běží jen na tvém počítači, na adrese `http://127.0.0.1:8377`. Když port používá něco jiného,
  změň `port` v `config.json`.
- Čísla čte z oficiálního lokálního API hry (`https://127.0.0.1:2999`). Nesahá do paměti hry ani do ní nic neposílá.
- Obraz bere přes Windows Graphics Capture, stejně jako běžné nahrávací programy.
- Odehrané hry (Summoner's Rift, aspoň 10 minut) ukládá do `historie.json`, klipy a důvody smrtí do `rozbory`,
  poznámky do `poznamky.json`, rozcvičky do `rozcvicka.json`. Nic neodchází z počítače.
- Potřebuje Python 3.12+ na Windows, žádné další balíčky.
- Texty jsou v kódu česky, anglické znění k nim je v `en.json`. Když nějaké chybí, `test_jazyk.py` spadne.
- Testy: `python -m unittest`

## Pravidla Riotu
Overlay neradí, co máš dělat, a minimapu čte až ze záznamu po hře.

Výjimka je časovač spellů soupeřů. Pravidla Overwolfu pro appky k League zakazují sledování cooldownů
summoner spellů soupeřů i „usnadňování hráčům sledovat je pomocí časovačů“, tedy i ruční časovač.
S touhle funkcí by appka registrací u Riotu nejspíš neprošla a její používání může ohrozit účet.
Proto je ve výchozím stavu vypnutý. Bez něj se overlay drží toho, co pravidla dovolují. Riot chce, aby produkty pro hráče
byly registrované na https://developer.riotgames.com, než je začneš používat nebo sdílet.

LoL cíle isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone
officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties
are trademarks or registered trademarks of Riot Games, Inc.

## Licence

[MIT](LICENSE). Platí pro kód. Obrázky ze hry na snímku a v `test_ikony.rgb` patří Riot Games.
