# Changelog

All notable changes to LLSM are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## v0.3.33 — SCIA's own pile copy measured (2026-12-17)

### Changed
- **Een paal kopiëren in een model dat in SCIA getekend is, blijft geweigerd; de weigering noemt nu ook SCIA's eigen kopieeropdrachten.** Op een kopie van de kademuur is geprobeerd of LLSM SCIA zelf een paal kan laten kopiëren, in LLSM's eigen verborgen SCIA en zonder het venster te bedienen. Alleen "alles selecteren" is aan te roepen, niet één staaf; Kopiëren meldt meteen "gelukt" maar verandert niets, en Meerdere kopieën opent een venster waarin het aantal kopieën en de afstand ingevuld moeten worden. Dat invullen doet LLSM niet. In SCIA zelf kan de ingenieur de paal kopiëren met Meerdere kopieën; de optie "Kopieer add. gegevens" hoort de beddingen en opleggingen mee te nemen (niet gemeten). docs/verify/pile-copy.md

## v0.3.32 — Buckling data rebuilt by a calculation (2026-12-17)

### Changed
- **Een doorgerekend model kan nu verschoven worden: knikgegevens van staven houden een verschuiving niet meer tegen.** Gemeten op kopieën van brug N01, de kademuur en het demodek: elke staaf wijst naar één eigen record met alleen zijn lengte in stukken, de traagheidsmomenten van zijn doorsnede en de E-modulus van zijn materiaal; niets wat een ingenieur instelt. Een berekening schrijft ze altijd opnieuw, met dezelfde inhoud. Bij N01 haalde het wegschrijven van de knopen alle 28 weg, en de volgende berekening maakte ze per staaf exact gelijk aan het origineel; bij de kademuur en het demodek bleven ze onveranderd staan. LLSM meldt nu welke afgeleide gegevens (gegenereerde lasten, 3D-netgegevens, knikgegevens) het wegschrijven heeft weggehaald; blijven knikgegevens staan, dan controleert LLSM ze record voor record. Brug N01 wordt nog geweigerd, nu om 7 soorten en de 9 plaatranden die LLSM niet leest. docs/verify/model-move.md
- **Een paal kopiëren in een echt model blijft geweigerd, nu met wat er gemeten is.** Drie routes geprobeerd op een kopie van de kademuur: wegschrijven zoals nu en SCIA de knikgegevens laten maken (dat lukt, ook voor de nieuwe paal), de staaf met SCIA's eigen kolom "Type" (wordt genegeerd), en SCIA's OpenAPI (die herschreef elke staaf en doorsnede van het model). Een paal die in SCIA getekend is, bevat gegevens die LLSM niet kan wegschrijven (bij de kademuur een blok met onder meer zijn eigen plek, bij N01 het staaftype kolom). De weigering zegt dat nu, in plaats van dat de knikgegevens niet te kopiëren zijn. docs/verify/pile-copy.md

## v0.3.31 — Bridge N01's refused kinds measured (2026-12-17)

### Changed
- **Bij het verschuiven van een model zijn de 14 soorten van brug N01 gemeten; 6 ervan houden een verschuiving niet meer tegen.** Op een kopie van N01 is elk object van elke soort voor en na een verschuiving vergeleken, en een berekend demodek met dezelfde soorten is verschoven en opnieuw doorgerekend (exact dezelfde krachten). Interne randen van platen, snijlijnen van platen, randen op platen en de voorspantabel gaan mee met de knopen; LLSM controleert ze na het wegschrijven object voor object. Door SCIA gegenereerde lasten en 3D-netgegevens haalt SCIA zelf weg zodra knopen verschuiven; LLSM meldt dat, en de volgende berekening maakt ze opnieuw op de nieuwe plek. De overige soorten weigeren nog steeds, nu met wat er gemeten is: middelingsstroken, snedes op platen en een maatlijn blijven op hun oude plek staan; knikgegevens van staven verdwijnen (N01) of blijven op hun oude coördinaten staan (demodek), en de berekening maakt nieuwe, waarvan niet is aangetoond dat ze gelijk zijn aan die van de ingenieur; bouwlagen, selecties en netpunten veranderen niet, maar zijn niet met een berekening bewezen. Brug N01 wordt daardoor nog steeds geweigerd (8 soorten in plaats van 14, en 9 plaatranden die LLSM niet leest), en een doorgerekend model met staven ook: op beide gemeten modellen maakte de berekening knikgegevens voor elke staaf. docs/verify/model-move.md

## v0.3.30 — Results per load case at a point (2026-12-16)

### Added
- **Snedekrachten per belastinggeval in een punt van een opgeslagen model, en een combinatiesleutel daar opgeteld (voor IDEA).** "Wat zijn de snedekrachten per belastinggeval in brugdek.esa in het punt x = 6, y = 0, z = 0?" laat SCIA een kopie lineair doorrekenen met per belastinggeval een resultaatklasse, en geeft per geval wat SCIA op die plek afdrukt: N, Vy, Vz, Mx, My, Mz aan een staafeinde en mx, my, mxy, vx, vy, nx, ny, nxy in een knoop van een plaat, met de plek en de afstand tot het gevraagde punt. Met een sleutel (gevallen en factoren, zoals SCIA die bij een piek toont) of een lineaire combinatie telt LLSM factor x geval op; gemeten op het demodek is die som gelijk aan SCIA's eigen waarde van de omhullende op dezelfde plek. Een omhullende zonder sleutel wordt geweigerd (een omhullende is geen som), net als normcombinaties. Het antwoord is zo volledig als het XML-document van het model: op het demodek elk staafeinde maar van een plaat alleen de uiterste waarden, en brug N01 heeft geen XML-document. Dan noemt LLSM de dichtstbijzijnde afgedrukte rij en de eenmalige stap in SCIA (een XML-document met Extreem = Geen). Het model zelf verandert niet. Ook zonder chat: `llsm results-at <model> --x .. --y .. --z .. [--cases ...] [--key ...]`. docs/verify/results-at-point.md

## v0.3.29 — A pile copied from the chat (2026-12-16)

### Added
- **Een paal kopiëren naar nieuwe plekken, vanuit de chat.** "Kun je twee palen toevoegen op x = 3, y = 2 en x = 1,5, y = 1 met dezelfde lengte, doorsnede, beddingen en opleggingen als paal C2?" geeft eerst een overzicht: de paal zoals LLSM hem leest (lengte, kop- en voetniveau, doorsnede, beddingen, opleggingen, scharnieren) en per nieuwe paal de namen en de plek. Na je akkoord komen de palen in een nieuw bestand naast het origineel (`<model>_llsm-NN.esa`); het origineel blijft ongewijzigd. LLSM vergelijkt daarna elke kopie byte voor byte met de bronpaal (alleen nummers en plek mogen verschillen) en controleert dat verder niets in het model veranderd is. Scharnieren van de bronpaal gaan mee; met "scharnierend" krijgt een kopie van een paal zonder kopscharnier er een (rotaties vrij; dwarskracht gaat er nog wel doorheen). Een nieuwe kop moet in een horizontale plaat liggen: gemeten op het demodek dragen zulke palen mee (een paal buiten de plaat draagt niets van de plaat), en de verkeerslast blijft in totaal gelijk. Lasten op de paal worden niet meegekopieerd. Geweigerd wordt ook een paal met een staaftype (kolom, balk) dat LLSM niet kan schrijven, en een model met openingen in platen. Een model waarvan de staven SCIA's knikgegevens hebben, wordt geweigerd: LLSM kan die niet kopiëren, en op de kademuur verdwenen ze bij het wegschrijven van een staaf zelfs uit het hele model. Daardoor worden de kademuur en brug N01 nu allebei geweigerd. Ook zonder chat: `llsm pile-copy <model> --like C2 --at 3,2 [--at ...] [--hinged] [--write]`. docs/verify/pile-copy.md

## v0.3.28 — A whole model moved from the chat (2026-12-15)

### Fixed
- **Een lijnscharnier of lijnlast op een plaatrand die vanaf het einde van de rand is ingevoerd, staat nu aan de goede kant.** LLSM las niet of een positie vanaf het begin of vanaf het einde van de rand was ingevoerd en nam altijd "vanaf het begin" aan. Op brug N01 lag lijnscharnier L5 daardoor aan de verkeerde kant: LLSM noemde 0 tot 0,48, SCIA 0,52 tot 1. Nu wordt zo'n positie omgerekend naar "vanaf het begin", en het antwoord zegt erbij dat hij vanaf het einde is ingevoerd. Dit lost het bekende probleem van v0.3.26 op. De controle tegen SCIA's eigen rapport van brug N01 slaagt nu op alle 13 tabellen.

### Added
- **Een heel model verschuiven, met opleggingen en belastingen, vanuit de chat.** "Kun je het model inclusief alle belastingen en opleggingen 2 meter verschuiven in positieve z-richting?" geeft eerst een overzicht: wat LLSM verschuift (knopen en vrije vlakbelastingen), wat vanzelf meegaat (staven, platen, opleggingen, scharnieren, lijnscharnieren, lasten op staven, platen en randen), en de ligging van het model voor en na. Na je akkoord komt het verschoven model in een nieuw bestand naast het origineel (`<model>_llsm-NN.esa`); het origineel blijft ongewijzigd. LLSM leest het nieuwe bestand terug en meldt alleen succes als elke knoop (dezelfde knoop, niet een nieuwe) en elke vrije last precies over de vector verschoven is en verder niets veranderd is. Een model met iets wat LLSM niet kan verschuiven of niet kan aantonen dat het meegaat, wordt geweigerd, met de soorten en aantallen erbij. Brug N01 wordt zo geweigerd: er zitten 14 soorten in die nog niet gemeten zijn (onder meer door SCIA gegenereerde lasten, interne randen van platen, middelingsstroken en snijlijnen van platen). Gemeten op het demodek met opleggingen, scharnieren en vrije lasten van elke soort: na een schuine en een verticale verschuiving geeft de berekening exact dezelfde krachten. Reken daarna opnieuw in SCIA: opgeslagen resultaten horen bij de oude ligging. Ook zonder chat: `llsm move <model> --dz 2 [--write]`. docs/verify/model-move.md
- **Posities op een plaatrand in meters worden gelezen.** Een lijnlast of lijnscharnier die in meters langs de rand is ingevoerd, gaf "niet gelezen"; nu staan de meters erbij, en vanaf welk eind ze gemeten zijn. Op brug N01 waren dat 27 lijnlasten; alle 27 komen overeen met SCIA's rapport. docs/verify/model-contents.md

## v0.3.27 — Combination factors changed from the chat (2026-12-15)

### Added
- **Factoren in je eigen combinaties aanpassen, vanuit de chat.** "Zet BG06-1 t/m BG06-18 op 0,7 in alle BGT-frequente combinaties" geeft eerst een overzicht per combinatie (oud → nieuw), zegt het als de factoren nu verschillen (bijvoorbeeld 0,8 in de basis en 0,64 in situatie 1/2) en vraagt één keer. Na je akkoord komt de wijziging in een nieuw bestand naast het model (`<model>_llsm-NN.esa`); het origineel blijft ongewijzigd. LLSM leest het nieuwe bestand terug en meldt alleen succes als elke gewijzigde factor klopt en verder niets in het model veranderd is. Alleen omhullende en lineaire combinaties; normcombinaties (EN-...) worden geweigerd, omdat SCIA daar zelf de factoren bepaalt. SCIA's eigen kopieën (`<naam>.1`) passen zich vanzelf aan. Gemeten op een kopie van brug N01 (770 MB): 108 factoren in 101 s, opgeslagen resultaten en rapporten blijven staan; reken daarna wel opnieuw in SCIA. Doorgerekend volgt SCIA de nieuwe factoren: bij een lineaire combinatie exact de som van factor × belastinggeval. Ook zonder chat: `llsm combinations <model> --cases ... --factor ... [--name ...] [--write]`. docs/verify/combination-edit.md

## v0.3.26 — LLSM's reading checked against SCIA's own report (2026-12-14)

### Added
- **Controle van wat LLSM uit een model leest tegen het rapport dat SCIA er zelf van afdrukte.** Een nieuw script (`scripts/check_against_scia_report.py --model <esa> --report <pdf>`) legt LLSM's uitlezing naast de invoertabellen van het SCIA Engineering report (PDF): combinaties met hun factoren, resultaatklassen, belastinggevallen en -groepen, staven, opleggingen, scharnieren, lijnsteunpunten, lijnscharnieren en lasten. Per tabel zegt het hoeveel regels elke kant heeft, hoeveel er gelijk zijn, elk verschil, en wat een kant niet zegt (niet afgedrukt, of niet door LLSM gelezen). Het schrijft niets en SCIA is niet nodig. Het slaagt alleen als elke gevraagde tabel gevonden en vergeleken is en niets verschilt (exitcode 0); een verschil of een tabel die niet vergeleken kon worden geeft 1, een verkeerde invoer (onbekende tabelnaam, geen SCIA-model, geen PDF) geeft 2. Nodig: PyMuPDF (`pip install -e .[verify]`). Gemeten op brug N01 met het rapport van de constructeur: 12 van de 13 tabellen gelijk in elke vergeleken waarde, waaronder alle 1652 factoren in de 34 combinaties, de 150 vrije vlaklasten en de posities van 273 van de 338 lijnsteunpunten (van de andere 65 leest LLSM de positie niet). docs/verify/model-contents.md

### Fixed
- **"Welke combinaties zitten erin?" op een groot model noemt nu elke combinatie.** Pasten niet alle factoren in één antwoord, dan gaf de chat er 20 namen bij in plaats van alle weggelaten combinaties; op brug N01 zei de chat daarom dat er een combinatie ontbrak. Nu staan alle namen erin (tot 200, en het antwoord zegt het als het er meer zijn), met per soort hoeveel het er zijn.

### Known issues
- **Een lijnscharnier waarvan de positie vanaf het einde van de rand is ingevoerd, geeft LLSM aan de verkeerde kant van de rand.** Gevonden met de nieuwe controle: lijnscharnier L5 van brug N01 ligt volgens SCIA op 0,52 tot 1 van de rand (ingevoerd als 0 tot 0,48 vanaf het einde); LLSM noemt 0 tot 0,48 vanaf het begin. Nog niet opgelost; tot dan klopt de positie van een lijnscharnier alleen als die vanaf het begin is ingevoerd.

## v0.3.25 — SCIA's start tried again at once (2026-12-11)

### Fixed
- **Een SCIA-start die mislukt, wordt meteen opnieuw geprobeerd in plaats van na 3 minuten wachten een fout.** SCIA's eigen start geeft het op als SCIA niet binnen ongeveer 30 s bij zijn licentiecontrole is (gezien bij de eerste start in een nieuw Windows-profiel en één keer gewoon in je eigen profiel; een licentievraag die daarna op antwoord wacht telt niet mee). LLSM las dat antwoord niet en wachtte daarna nog 3 minuten op iets wat niet meer kwam, waarna de stap mislukte. Nu ziet LLSM het direct, stopt die half gestarte SCIA en start er één keer een nieuwe. Gemeten: een start die SCIA opgaf was na 64 s alsnog klaar, waar het eerst na 3,5 minuten mislukte; geeft ook de tweede start het op, dan volgt na 72 s een gewone melding met SCIA's eigen reden en wat je kunt doen. In je eigen profiel gaf SCIA's eerste start het op 11 december ook één keer op; de tweede start werkte. De eerste-start-fouten in de tests van 10 december kwamen vooral door de testopzet: die liet SCIA in een leeg Windows-profiel starten. docs/verify/scia-start.md

### Added
- **`LLSM_HOME` verplaatst LLSM's eigen map** (gesprekken, instellingen, logboeken, het startmodel). Bedoeld voor tests die je eigen gesprekken niet mogen raken; je Windows-profiel blijft dan gewoon staan, zodat SCIA normaal start. De unit-tests gebruiken het zelf ook: ze schreven tot nu toe in je eigen panel- en chatlogboek.

## v0.3.24 — SCIA's numbers come with the calculation (2026-12-10)

### Fixed
- **Na het rekenen staan SCIA's krachten en doorbuigingen in het antwoord: een lokaal model verzon ze in de proef daarna niet meer.** Het antwoord van een berekening bevatte geen getallen, terwijl de notitie erbij zei "deze getallen komen van een kopie"; een lokaal model sloeg daarna soms de resultaattools over en schreef zelf een tabel. Nu geeft de berekening zelf SCIA's uitkomsten mee: per belastinggeval en staaf de krachten in kN en kNm en de doorbuiging in mm, dezelfde getallen als `get_beam_inner_forces` en `get_beam_deflection`, met één zin dat alleen deze getallen gemeld mogen worden en een handberekening alleen als handberekening. Dat geldt voor een model tot 12 belastinggevallen x staven; een groter model krijgt geen getallen maar wel de opdracht de resultaattools aan te roepen. Een materiaal zonder kwaliteit: krachten wel, doorbuiging niet, met de reden. De uitleg van de tools en de werkinstructies zijn niet veranderd. Gemeten met hetzelfde lokale model (Qwen3.5-35B), 30 rekenbeurten per variant: met het oude antwoord 2 keer verzonnen, met de getallen in het antwoord 0 keer (en sneller: 23,5 s tegen 26,7 s, minder stappen). Met echte SCIA via het venster gaven alle 10 rekenbeurten SCIA's getallen (8 lokaal, 2 via Claude Code). **Let op:** 2 tegen 0 in 30 kan toeval zijn, en een model kan getallen die het krijgt nog steeds negeren; vertrouw krachten en doorbuigingen alleen als de stappen een berekening of resultaattool tonen. docs/verify/calc-results-in-answer.md

### Changed
- **Het proefscript voor lokale modellen meet nu ook verzonnen resultaten**: elke bouwvraag met "reken het door", daarna de vervolgvraag met "reken opnieuw", en per beurt of het antwoord SCIA's grootste moment en doorbuiging noemt of andere getallen. De berekening is nep (geen SCIA) maar gaat door LLSM's eigen code; `--results-answer bare` meet het oude antwoord ter vergelijking. Het script eindigt alleen met 0 als elke bouwrun slaagde en elke rekenbeurt SCIA's getallen gaf. De samenvatting telt alles uit de beurten zelf: oordelen, fouten apart, mediaan tijd en stappen per beurt, grootste verzoek.

## v0.3.23 — Every route uses Claude Code's tools (2026-12-10)

### Changed
- **Een lokaal model (en de API-, OpenAI- en Gemini-chat) kan nu doorwerken in het model dat het bouwde.** Tot nu toe begon elk verzoek in het chatvenster met een nieuw model en sloot SCIA aan het eind; vragen als "maak de overspanning 8 m" bouwden alles opnieuw. Nu gebruiken alle routes dezelfde gereedschappen en werkinstructies als Claude Code, van dezelfde server: het model en SCIA blijven tussen de berichten bestaan, wijzigen gaat met de wijzigtools, en ook de tools voor opgeslagen modellen (beddingen, verkeer, rapport, inhoud) zijn er in elke chat. Wat er later aan Claude Code wordt toegevoegd, krijgt het lokale model vanzelf ook: er is maar één lijst. SCIA draait alleen nog in die server, nooit in het venster zelf. Elk antwoord van een tool zegt welk model er geladen is; is dat leeg of niet het model van deze chat (een hervatte of nieuwe chat), dan vragen de instructies het model het opnieuw te bouwen in plaats van het model van een andere chat te wijzigen. Gemeten op hetzelfde lokale model (Qwen3.5-35B): van 2 naar 8 van 9 geslaagde runs, en "maak de overspanning 8 m" gaf in alle 9 een goed model, in 8 daarvan als wijziging van het bestaande model. Met echte SCIA via het venster: bouwen, doorrekenen en wijzigen in hetzelfde model werkt op de lokale en de Claude Code-route, en wisselen tussen die twee houdt het model en SCIA. **Let op:** het lokale model gaf twee keer een tabel met krachten en doorbuiging zonder de resultaattools aan te roepen, dus verzonnen; vertrouw alleen getallen waarbij de stappen `get_beam_inner_forces` / `get_beam_deflection` te zien zijn. docs/verify/tool-parity.md
- **Een lokale server heeft meer context nodig.** De vaste tekst per verzoek (alle 32 tools met hun uitleg en de volledige werkinstructies) is ongeveer drie keer zo groot als de oude lijst van 19 tools: het eerste verzoek van een chat is nu zo'n 8.000 tokens (was 3.000) en een korte chat met één vervolgvraag haalde 15.297. Geef de server 32k context; 16k was in de proef bijna vol.
- **Stoppen (Esc) werkt in elke chat**, ook tijdens een tool die lang duurt: het venster wacht niet meer op die tool. Wat SCIA al begonnen was, kan nog afmaken.
- **Een berekening die nog loopt, staat niet meer als mislukte stap** in de lokale, API-, OpenAI- en Gemini-chat; alleen een echte fout krijgt een kruisje, zoals al in de Claude Code-chat.
- **De keuzes per veld staan nu ook in Claude Code's tools** (richting X/Y/Z, soort belastinggroep en -geval, duur, materiaalsoort, onderdeel van `model_contents`), met de korte uitleg per veld die alleen de andere routes hadden.
- **Het proefscript voor lokale modellen** draait tegen dezelfde server en meet nu ook een vervolgvraag in dezelfde chat, of het eerste gereedschap bij een vraag over een opgeslagen model het juiste is, of het antwoord alleen Latijns schrift bevat, en hoe groot het verzoek werd. Het start nooit SCIA of ESA_XML en leest of schrijft geen opgeslagen model.

### Fixed
- **Het venster vindt zijn server ook als Windows het poortbestand even weigert.** Bij het opstarten leest het venster het poortnummer dat de server wegschrijft; viel dat lezen samen met het wegschrijven, dan gaf Windows "toegang geweigerd" en gaf het venster het op terwijl de server draaide, zodat elke chat zonder SCIA-gereedschap werkte. Gezien bij het testen van deze versie.

## v0.3.22 — Read what is in a saved model (2026-12-02)

### Added
- **Vraag wat er in een opgeslagen model zit.** "Welke combinaties zitten er in brug.esa?", "met welke factor zitten BG06-1 t/m BG06-18 in de BGT-freq combinaties?", "welke opleggingen en scharnieren?", "wat staat er in BG13?": de nieuwe tool `model_contents` leest het .esa-bestand zelf, zonder SCIA, en schrijft niets. Combinaties met per belastinggeval de factor en hun soort (omhullende, lineair, EN), resultaatklassen, puntopleggingen (vrij / star / veer in MN/m, in het assenstelsel van de knoop of globaal), scharnieren op staven, lijnscharnieren op plaatranden, lijnveren langs palen, en per belastinggeval de lasten op platen, plaatranden, interne randen en vrije vlak-, lijn- en puntlasten met waarde. Combinaties die SCIA zelf maakt (kopieën `<naam>.1`, uitgeklapte EN-combinaties) blijven weg tenzij gevraagd. Wat niet gemeten is, wordt nooit geraden: puntmomenten staan er alleen met naam, lasten die SCIA zelf genereert alleen als aantal, en een positie die absoluut of vanaf het eind is opgegeven als "niet gelezen". Ook zonder chat: `llsm contents <model> [--part combinations --kind BGT --cases "BG06-1..BG06-18"]`, en in de API- en lokale chat. Gemeten op vier bestanden die SCIA zelf met bekende waarden schreef (alles exact terug) en op Geerts brug N01 en twee kademuren (elke tabel gelezen, op een paar lasten na die alleen met naam staan; 1 tot 33 s). Twee vragen tegelijk over hetzelfde bestand lezen het één keer. Een belastinggeval dat niet bestaat wordt geweigerd met de gevallen die er wel zijn, een filter dat bij de vraag niet hoort wordt genoemd in plaats van stil genegeerd, en een naam die alleen op SCIA's eigen kopieën past zegt dat. Nog niet naast SCIA's eigen tabellen gelegd: het rapport van N01 liet zich niet afdrukken; vijf combinaties om in SCIA na te kijken staan in het verificatiedocument. docs/verify/model-contents.md

### Documentation
- **Geerts antwoord van 2 december** in het wensenregister: zijn brugmodel N01 (gelezen), zijn manier voor IDEA via de combinatiesleutel bij elke piek (docs/11 §8, hergebruik van het toetsmodel), en de belastingnota 3.1 voor kademuren. Zijn combinaties blijken omhullenden met een factor per geval, geen EN-normcombinaties (docs/12 §8).

## v0.3.21 — Calculate a chat-built model with real materials (2026-11-25)

### Added
- **Materialen met hun echte stijfheid en gewicht.** Zeg de kwaliteit ("C30/37", "C20/25", "S235", "S355"), ook in een naam als "Beton C30/37", en LLSM zoekt hem op in SCIA's materiaalbibliotheek (hoofdletters en spaties maken niet uit); SCIA rekent dan met de E en het gewicht van die kwaliteit, voor beton en staal. Houtklassen (C24) en wapeningsstaal worden wel gevonden maar zijn niet gemeten: daarvoor geen doorbuigingen. Een onbekende kwaliteit wordt geweigerd met de dichtstbijzijnde namen; een soort die niet bij de kwaliteit past (staal met C30/37) ook, want SCIA negeert de kwaliteit dan stilletjes. Een materiaal mag gewoon "C30/37" heten. Gemeten op een ligger van 12 m, 1000 x 600 mm, 9 kN/m: 4,14 mm doorbuiging in C30/37 (hand 4,11), 0,647 mm in S 355 (hand 0,643), 3,74 mm in C45/55 (hand 3,72). docs/verify/calc-run.md
- **Doorbuigingen in de chat.** `get_beam_deflection` geeft de doorbuiging (mm) en hoekverdraaiing (mrad) op de doorsneden die SCIA exporteert, plus de grootste doorbuiging van het model in dat belastinggeval. Alleen als elk gebruikt materiaal een kwaliteit heeft; anders noemt het antwoord het materiaal zonder.
- **Een ligger op scharnier en rol rekent nu gewoon.** Zo'n ligger kan nog om zijn as draaien en zijwaarts om het scharnier zwaaien; SCIA gaf dan soms geen resultaten. LLSM zoekt voor elke push, wijziging en berekening welke bewegingen de opleggingen vrijlaten. Werkt er geen last op, dan houdt LLSM een oplegging in een extra richting vast (precies één per vrije beweging, dus de krachten veranderen niet) en zegt dat in één zin. Werkt er wel last op, dan is het een mechanisme en weigert `run_analysis` vóór het rekenen, met wat er kan bewegen. Gemeten: enkele ligger 162,0 kNm (hand 162), doorgaande ligger 161,71 kNm boven de steun (hand 162), ook schuin in het vlak. De zijbalk toont het type oplegging dat je vroeg.
- **De chat rekent een model door en leest de krachten terug.** Een model uit de chat komt in een kopie van het LLSM-startmodel; `run_analysis` laat SCIA's batchprogramma een opgeslagen kopie doorrekenen terwijl SCIA open blijft, op de manier van de VIKTOR-apps. Daarna geeft `get_beam_inner_forces` de krachten per staaf (uiteinden en extremen) in kN en kNm. De testligger van 2 x 12 m geeft 161,19 kNm boven de middensteun (handberekening 162), en na een wijziging naar 12 kN/m 214,93 kNm (hand 216). docs/verify/calc-run.md
- **De chat zegt vooraf hoe lang het rekenen duurt.** `push_model` geeft een schatting uit de modelgrootte (gemeten: 35 s voor 2 staven, 150 s voor 200 staven met 10 belastinggevallen); boven 2 minuten vraagt `run_analysis` eerst om bevestiging. Duurt het langer dan één aanroep, dan rekent SCIA door en wacht een volgende `run_analysis` erop.
- **`llsm start-model <template.esa>`** zet het startmodel eenmalig klaar (een SCIA-24-kopie van het model van de kademuren-app, met een gecontroleerde resultatenexport); `llsm diagnose` meldt of het er is.

### Fixed
- **Een push die SCIA niet binnenkreeg, heette toch gelukt.** SCIA's ontvanger begint soms aan een push en maakt hem niet af; `push_model` zei dan ok en de berekening faalde later met een raadselachtige melding. Nu kijkt LLSM na de push in een kopie van SCIA's project of de belastinggevallen er zijn (en `run_analysis` nog eens in zijn eigen kopie). Zo niet, dan zegt het dat, sluit het zijn eigen SCIA en houdt het model: opnieuw `launch_scia` en `push_model`. Gezien bij het testen via de chat; docs/verify/calc-run.md
- **Doorsneden stonden een kwartslag gedraaid.** SCIA wil eerst de hoogte en dan de breedte; LLSM gaf breedte en hoogte. Een ligger van 1000 x 600 mm stond er als 600 breed en 1000 hoog, met een 2,8 keer te kleine doorbuiging. De tools blijven breedte x hoogte zeggen. Het proefscript van de lokale modellen vergelijkt de maten nu in volgorde.

### Changed
- **Resultaten horen bij één modelversie.** Elke push en elke wijziging maakt eerdere resultaten ongeldig, ook van een berekening die nog loopt: die wordt weggegooid en gemeld, nooit getoond.
- **Namen uit het startmodel worden geweigerd** (SCIA's materiaalbibliotheek, de doorsneden, LG1, BG1, de lagen): SCIA weigert ze of rekent het model dan stilletjes niet. Een materiaal dat naar zijn eigen kwaliteit heet ("C30/37") mag wel.
- **Nog een keer `run_analysis` zonder wijziging rekent niet opnieuw**: de chat krijgt de vorige uitkomst terug. De schatting is grof: dezelfde ligger deed er bij het testen 23 tot 64 s over (schatting 30 s).
- De rapportroute en de berekening delen de rekenstap; het lezen van SCIA's XML-export staat nu in het pakket.

### Removed
- De rekenopdracht via SCIA's koppeling en het uitlezen via de resultatenkoppeling: die doen op deze licentie niets (v0.3.18).

## v0.3.20 — Wishes in one register (2026-11-25)

### Documentation
- **Alle wensen van de constructeurs op één plek, met de stand van nu.** `docs/14-wishes.md` zet elke wens uit de mails (30-10 t/m 24-11) naast wat de code nu doet en welk plan erover gaat. De vijf vragen van Geert staan erin: model verschuiven, palen kopiëren en scharnieren, belastingnota inlezen, combinatiefactoren aanpassen, krachten voor IDEA. Combinaties gaan in het plan naar voren (drie collega's vragen erom). Ook in het plan: eerst moet LLSM opleggingen, scharnieren en de inhoud van combinaties leren lezen, anders kan het een verschuiving of gekopieerde paal achteraf niet controleren. Plannen bijgewerkt: docs/09 (volgorde), docs/11 §8 (staven naar IDEA), docs/12 §8 (bestaande combinaties aanpassen); TODO met de open punten. Geen codewijziging.

## v0.3.19 — Local models from the menu (2026-11-25)

### Fixed
- **Een lokale server (Ollama, LM Studio) staat nu in het menu Switch Model.** Het menu vroeg de modellen alleen aan een chat die al met die aanbieder liep, en die kon je alleen uit datzelfde menu starten; er stond dus altijd "(no models available)". Nu vraagt LLSM de server zelf, op de achtergrond, bij het opstarten, na het opslaan in de wizard en bij elk openen van het menu (een later binnengehaald model verschijnt dan vanzelf). Staat de server uit of heeft hij niets, dan zegt het menu dat: "(server not reachable at …)" of "(server has no models)". Een lege lijst wordt niet meer voor de hele sessie onthouden. De testknop in de wizard gebruikt dezelfde vraag en onderscheidt nu ook "niet bereikbaar" van "geen modellen"; het menu wacht hooguit 3 s op de server, de testknop 10 s. docs/verify/local-models.md
- **Een denkend model stopt de chat niet meer halverwege met een leeg antwoord.** Zo'n model zette zijn volgende tool-aanroep in zijn denkblok; de server gaf dan een lege beurt terug en LLSM zag dat als het eindantwoord. Nu vraagt LLSM het model tot twee keer om door te gaan, en zegt anders duidelijk dat het model stopte en na hoeveel tool-aanroepen. Met denkmodus aan van 3 naar 8 van de 9 geslaagde runs. Een lege beurt door een tokenlimiet of een inhoudsfilter wordt als zodanig gemeld, zonder doorvragen. Ook voor OpenAI; bij Gemini de duidelijke melding zonder doorvragen.
- **Een fout van de lokale server zegt wat er aan de hand is.** Elke fout las als "deze server ondersteunt geen tool-aanroepen", ook als de server gewoon niet draaide; met de tools nu standaard aan zou dat iedereen op het verkeerde been zetten. Nu: niet bereikbaar (draait de server?), geen antwoord op tijd, sleutel geweigerd, adres of modelnaam onbekend (404: eindigt de URL op /v1?), te veel verzoeken, of het model kan echt geen tools (dan pas de verwijzing naar de schakelaar onder Tools). Het menu en de testknop in de wizard melden een adres zonder /v1 ook zo.

### Changed
- **Een lokale chat heeft de SCIA-tools aan.** Wie een lokaal model uit het menu kiest, komt op de route die gemeten is; via Tools zet je ze per chat uit.

### Added
- **`scripts/local_model_trial.py`: meet zelf of een lokaal model modellen kan bouwen.** Drie gewone Nederlandse opdrachten (ligger, portaal, doorgaande ligger), elk een paar keer, gecontroleerd op wat er echt gebouwd is. Gemeten: bij Qwen3.5-35B-A3B haalde het gebouwde model in 17 van 18 runs alle controles, en in 16 daarvan kwam er ook een eindantwoord; een 7B-model slaagde in 1 van 9. Het script telt een run alleen als geslaagd met een goed model én een echt antwoord.

## v0.3.18 — Honest calculation answer from the chat (2026-11-23)

### Fixed
- **"Berekening gelukt" zonder resultaten is weg.** `run_analysis` meldde ok terwijl SCIA niets had berekend; nu is het alleen ok als SCIA echt krachten teruggeeft voor de eerste staaf en het eerste belastinggeval. Anders zegt het, net als beide resultaattools, in gewone taal dat het model met net in SCIA staat maar niet berekend is, en dat je in SCIA zelf rekent. De rekenopdracht die LLSM kan sturen is SCIA's "verborgen lineaire berekening", die SCIA's eigen configuratie alleen voor intern gebruik bij SCIA toestaat. docs/verify/calc-run.md
- **Een veranderlijk of buitengewoon belastinggeval krijgt het type Statisch.** Het werd als Standaard geschreven; bij een veranderlijk geval weigert SCIA's rekenkern dat ("Voorbereiding van statische belastingsgevallen: NIET OK"), ook als je in SCIA zelf op Berekenen drukt. Permanente gevallen blijven Standaard of Eigen gewicht. Een onbekend type wordt met naam geweigerd in plaats van een fout te geven.
- **Na een wijziging aan het model gelden oude resultaten niet meer.** Na een nieuwe push of een bewerking geven de resultaattools geen antwoord meer uit de vorige berekening; eerst opnieuw `run_analysis`.

### Added
- **Proef: krachten van een chatmodel via SCIA's eigen rapport.** De testligger, in een kopie van een model met rapport gezet en via de bestaande rapportroute doorgerekend en geprint, geeft het steunpuntsmoment −161,19 kNm (handberekening 162). De proefscripts staan in `phase0/calc/`, de uitkomsten in docs/verify/calc-run.md; in de chat zit deze route nog niet.

### Changed
- **De oorzaak in docs/06 is gecorrigeerd.** Lege resultaten kwamen niet door een fout in het opzoeken van het belastinggeval; dat opzoeken klopt. De voorgestelde C#-hulp is geschrapt.

## v0.3.16 — README up to date (2026-11-16)

### Changed
- **README bijgewerkt tot v0.3.15.** De status noemt nu elke release sinds fase 1 met zijn verificatierapport (beddingen, pilot, rijdende last, rapport, verkeersregels, builder); de projectindeling klopt weer met de mappen; de documententabel loopt tot plan 13 en wijst naar `docs/verify/`; bij de belastinggevallen staat dat het type uit de groep komt en dat namen uniek zijn. Bij de beperkingen staat nu dat LLSM geen belastingcombinaties in een model schrijft, en dat het niet aan een met de hand geopende SCIA kan koppelen (beddingen en rijdende last schrijven daarom een nieuw bestand, het rapport print van een kopie).

## v0.3.15 — Model builder: load-case types and duplicate names (2026-11-16)

### Fixed
- **Belastinggevallen krijgen het juiste type.** Een geval in een veranderlijke groep (of verkeer, `Moving`) wordt nu als veranderlijk geschreven, niet meer altijd als permanent, met duur kort tenzij je een andere duur geeft; brand en aardbeving als buitengewoon, voorspanning als permanent. Op te heffen met `action_type`. Wat SCIA's model niet aanneemt (eigen gewicht in een veranderlijke groep, een duur op een permanent geval) wordt met reden geweigerd. docs/verify/builder-rules.md
- **Dubbele namen worden geweigerd.** Een tweede knoop, staaf of last met een bestaande naam komt niet meer stilletjes in het model; de tool zegt welke naam al bestaat en voegt niets toe.
- **Wat SCIA's model weigert, meldt de tool.** Een object dat het model niet aanneemt, gaf geen fout en was er gewoon niet; nu `ok: false`, met welk object het was.
- **Verwijderen beschermt nu echt.** Een knoop, doorsnede of staaf die nog gebruikt wordt, kon zonder waarschuwing weg; nu noemt de tool wat ervan afhangt.
- **Een lijnlast aanpassen werkt.** `set_line_load_magnitude` meldde ok en veranderde niets; nu wordt de waarde echt gezet.
- **Het modeloverzicht in de zijbalk** (API-backends) was leeg en toonde lijnlasten zonder staaf en waarde; nu klopt het.

## v0.3.14 — Traffic by a plain request (2026-11-15)

### Added
- **Gewoon zeggen wat je wilt.** "Zet de verkeersbelasting LM1 op het brugdek (brugdek.esa)" is genoeg: de chat
  kiest zelf de route van het toetsmodel, zonder coördinaten, stap of dikte. In echte chatbeurten riep het model
  precies die route aan met alleen de bestandsnaam, ook bij "Kun je verkeer op het brugdek zetten?" (eerst de
  preview en de vraag, na "ja" wegschrijven).
- **Modellen op bestandsnaam (chat).** Elk hulpmiddel voor een opgeslagen model (bedding, rijdende belasting,
  rapport) vindt `brugdek.esa` of `kademuur_kaal` onder Documenten (de map van Windows, ook op OneDrive, en de
  lokale), of in de mappen van `LLSM_MODEL_DIRS`. Twee modellen met dezelfde naam: de chat vraagt welke, met beide
  paden. Geen enkel: hij zegt waar gezocht is. Een gevonden naam blijft die sessie hetzelfde bestand betekenen,
  zodat preview en wegschrijven over hetzelfde model gaan.
- **Rijlijn en dikte uit het model.** Met de toetsmodel-regels is de rijlijn de lengteas van de dekplaat en komt
  de dikte uit het `.esa`-bestand (gemeten op platen van 4 en 5 hoeken en een wand). Opgeven mag nog en gaat voor.

### Verified
- `docs/verify/phase4-traffic-rules.md`, "Natural request": echte chatbeurten met een gewone zin (de route en het
  weggeschreven bestand gecontroleerd: 3 groepen, 138 wielvlakken), opzoeken op naam via de MCP-server, de dikte
  op vijf modellen. Unit-tests 465; de vergelijking met het toetsmodel nog steeds 0 afwijkingen.

### Changed
- `path_mm` is bij `rule='toetsmodel'` niet meer nodig (CLI: `--path` alleen zonder `--rule`). Kan de dikte niet
  gelezen worden of verschillen de dekken, dan vraagt de tool erom; is er meer dan één dek, dan vraagt hij de rijlijn.

## v0.3.13 — Traffic rules of the plaatbruggen toetsmodel (2026-11-15)

### Added
- **Verkeer per rijstrook volgens het toetsmodel plaatbruggen.** `moving_load_preview` /
  `moving_load_apply` en `llsm moving-load` met `rule='toetsmodel'` (CLI `--rule toetsmodel
  --thickness <mm>`) zetten de LM1-tandem in elke rijstrook op de posities die het toetsmodel
  gebruikt: start 0,9 × dekdikte vanaf het einde, stappen van 1 m, 0,5 m rond steunpunten, elk
  midden van een overspanning. De rijstroken komen uit dezelfde regels: configuratie A (BG8000,
  vanaf de rechterrand), B (BG9000, vanaf de linkerrand) en C (BG10000, rijstrook 1 in het midden,
  met Conf. D bij drie rijstroken); "theoretisch" over de dekbreedte of "echt" over de rijbaan
  tussen de banden (`carriageway_mm`). Eén exclusieve groep per rijstrook en configuratie,
  `LLSM-ML <naam> L<rijstrook><conf>`, met de titel van het toetsmodel als omschrijving
  (`rs 1 - Conf. A - x = 3 m`). Alles in één update. De AI rekent geen regel uit: de code komt
  uit het toetsmodel zelf, vastgezet op commit `e8e44e7` (`src/llsm/traffic_rules/_toetsmodel/`,
  gemaakt met `scripts/vendor_toetsmodel_rules.py`; een test houdt de kopie gelijk aan het origineel).
  De dekranden komen uit de plaat, de steunpunten zijn de dekeinden of `supports_mm` (posities langs
  de rijlijn, of steunlijnen voor een scheef dek: elke rijstrook krijgt dan zijn eigen fijne stappen).
- **Wielen als vlaklast.** Elk wiel kan een vrije vlaklast van 0,4 × 0,4 m zijn, meegedraaid met de
  rijlijn (`contact='surface'`): standaard voor de LM1-tandem op een plaat, puntlasten blijven
  mogelijk (`contact='point'`, met de waarschuwing over lokale pieken).
- **Een voertuig deels naast het dek** wordt, zoals in het toetsmodel, niet geweigerd: wielen helemaal
  naast het dek vallen weg, een vlak dat over de rand steekt wordt heel geschreven en SCIA belast alleen
  het deel op het dek. De preview zegt hoeveel.

### Changed
- In een geval staat de echte LM1-last (150 / 100 / 50 kN per wiel in rijstrook 1 / 2 / 3, × α).
  Het toetsmodel zet 100 kN per wiel in elke rijstrook en past zijn factoren in de combinaties toe.
- **Ook de bestaande route (voertuig met vaste stap) schrijft de LM1-presets op een plaat nu als
  vlaklasten van 0,4 × 0,4 m.** Een eigen aslijst blijft puntlasten. `contact='point'` geeft het oude gedrag.

### Fixed
- **Lange tabellen in een `.esa` worden heel gelezen.** SCIA bewaart zijn gegevens in stukken van
  512 000 bytes; een tabel die langer is (42 belastinggevallen) liep door in het volgende stuk en werd
  half gelezen, zodat de controle weigerde. Het rapport met `cases_group` leest via dezelfde weg en is
  daarmee ook verholpen. De palen voor de bedding worden nu op dezelfde manier gelezen (op vijf modellen
  precies hetzelfde resultaat als eerder).
  Vrije vlaklasten die al in een model staan, worden nu ook gelezen en na het schrijven vergeleken; een
  vlaklast in een opslagvorm die LLSM niet kent, houdt het model niet tegen maar wordt alleen op naam gevolgd.

### Verified
- `docs/verify/phase4-traffic-rules.md`: tegen de eigen generatoren van het toetsmodel, 455 gevallen op
  vier dekken, 0 afwijkingen (wielvlakken binnen 1 mm). Op het demodek 42 gevallen, 138 van 138 vlakken
  teruggelezen, via de CLI en de MCP-server; doorgerekend: kolomkrachten = lasten op het dek (6202,5 kN
  per rijstrook, 202,5 kN voor een voertuig dat het dek op rijdt); het handgeval van fase 3 als punt- en
  als vlaklast 900,0 = 900,0 kN.

## v0.3.12 — Results report of existing SCIA models (2026-11-14)

### Added
- **Rapport van een bestaand model.** `llsm report preview|write` en de MCP-tools
  `report_preview` / `report_write` / `report_status` drukken het engineering report af dat in een
  opgeslagen `.esa` staat (SCIA's eigen rapport, met tabellen, eenheden en figuren)
  als PDF, Excel of RTF, zonder SCIA te openen en op een kopie: het model blijft
  ongewijzigd. Het Excel-bestand wordt altijd gemaakt en teruggelezen: `ok` alleen
  als elk resultaathoofdstuk resultaten bevat. Een rapport van het oude type
  ("Geen ondersteunde taak", gemaakt vóór SCIA 17) of met lege resultaattabellen
  wordt geweigerd, met de reden en wat het oplost; dan wordt de PDF niet eens
  gemaakt. Een resultaatklasse zonder combinaties wordt apart gemeld en keurt het
  rapport niet af. Met `calculate` rekent SCIA eerst een kopie lineair door; met
  `cases_group` krijgt elk belastinggeval van een LLSM-groep (rijdende belasting)
  een eigen hoofdstuk, via een combinatie en resultaatklasse per geval die alleen
  op de kopie bestaan; zet SCIA die combinaties ook in de eigen klassen van het
  model (zoals "Alle BGT"), dan meldt LLSM dat die hoofdstukken de losse gevallen
  meetellen. Uitvoer als `<model>_rapport-NN.pdf` (+ `.xlsx`) naast het
  model, nooit overschreven. In de chat loopt het afdrukken (5–15 min) als taak:
  `report_write` start hem meteen en `report_status` wacht telkens tot 4 minuten,
  omdat Claude Code een MCP-aanroep na 5 minuten afbreekt.

### Fixed
- **Sluit je het paneel terwijl SCIA nog werkt (een rapport, bedding of rijdende
  belasting), dan stopt de server die ESA_XML-run nu ook**; eerder liep hij als wees
  door. Een andere taak die dan start, hoort dat LLSM zelf SCIA gebruikt.

### Verified
- **Rapport** in `docs/verify/report.md`: via de MCP-server, de CLI en het echte
  paneel (take 7); plaat 21 van 21 tabellen, kolomkrachten en 900 kN gelijk aan de
  handberekening, 600 kN per geval van de rijdende belasting, een v19-model terecht
  geweigerd; afsluiten tijdens een afdruk laat niets achter.

### Changed
- **Langere chatbeurten in het paneel:** een beurt mag 45 minuten duren in plaats
  van 10, omdat de chat een rapport tot het eind volgt.

## v0.3.11 — Moving load on existing SCIA models (2026-11-12)

### Added
- **Rijdende belasting op een bestaand model ("treintje").** `llsm moving-load
  preview|apply` en de MCP-tools `moving_load_preview` / `moving_load_apply`
  zetten een voertuig op elke stap langs een rijlijn op een opgeslagen `.esa`:
  één belastinggeval per positie van de vooras, alle in één exclusieve,
  variabele belastinggroep `LLSM-ML <naam>`, zodat een combinatie steeds één
  positie neemt. Voertuig: eigen aslijst (kN, afstand achter de vooras in mm,
  spoorbreedte) of de LM1-tandem uit EN 1991-2 (TS1/TS2/TS3, α als factor).
  De rijlijn is een lijn of polylijn in plan; de wielen staan haaks erop, dus
  een scheve kruising is gewoon een scheve rijlijn. Op een plaat komt per wiel
  een vrije puntlast, op een balk één last per as. Weigert een stap die niet
  past (met stappen die wel passen), wielen naast het dek, wielen boven twee
  2D-delen tegelijk, een rijlijn naast de balkas, namen die al bestaan (met
  `replace` alleen LLSM's eigen, en niet als een eerdere, langere run restanten
  zou achterlaten), en meer dan 200 posities zonder bevestiging. Een dek op
  afschot telt mee; alleen wanden niet.
  Schrijft een nieuwe `<model>_llsm-NN.esa`, leest elke last, elk geval en de
  groep terug en meldt `ok` alleen als alles klopt; het origineel blijft
  onaangeroerd.
- **`read_loads`** in `llsm.scia.esa_file` leest knopen, 2D-delen met hun
  omtrek, belastinggroepen, belastinggevallen en puntlasten uit een opgeslagen
  model, gecontroleerd tegen de objecttellingen die SCIA in het bestand logt.
  Bedding gebruikt het niet, dus een onbekende indeling kan een bedding niet
  blokkeren. **`llsm.scia.load_xml`** bouwt de XML-update voor groepen,
  gevallen en puntlasten; `esa_xml.run_update` neemt het definitiebestand als
  parameter.

### Verified
- **Spike en handberekening** in `docs/verify/phase3-moving-load.md`: SCIA
  leest de XML in N en m; op een plaat van 6 × 4 m op vier kolommen tellen de
  kolomkrachten op tot precies de 900 kN aan wiellasten, verdeeld zoals de
  handberekening zegt; een tweede update met dezelfde namen overschrijft.
  Tooling in `phase0/moving_load/`; live-test `tests/live/test_moving_load_live.py`.
- **Via de app**: via de echte MCP-server en de CLI, ook met een rijlijn onder
  30°; na doorrekenen kloppen de kolomkrachten met de lasten (1800 en 900 kN)
  en per zijde met de statica binnen 0,5 %.

## v0.3.10 — Air and polish in the panel (2026-11-11)

### UX
- **Lucht en polish.** Een vaste luchtschaal in de chat: een halve regel wit tussen
  alinea's, lijsten, tabellen en code, een hele regel tussen berichten, ruimere koppen
  (Semibold) en tabelcellen, iets meer regelafstand. Een afgeronde invoerbalk die
  meegroeit met de tekst, met een ronde verzendknop (grijs zolang er niets te versturen
  is) die tijdens een antwoord een stopknop wordt (Esc stopt ook); de losse Send- en
  Cancel-knoppen vervallen. Zachte hover op het menu, de gesprekstitel en klikbare
  chat-acties ("Kopiëren", "… nog N rijen"). Nederlandse placeholder in de
  invoerbalk.

## v0.3.9 — Calmer panel (2026-11-10)

### UX
- **Rustiger paneel.** Twee balken bovenin (menu; gesprekstitel met de status
  rechts als klein tekstje), Send als gewone knop rechtsonder met Cancel ernaast,
  een kleine regel met naam en tijd ("Jij · 21:41"; datum erbij voor oudere
  berichten; heropende gesprekken in je eigen tijdzone, niet meer in UTC) boven
  elk bericht i.p.v. gekleurde badges. Jouw berichten staan op een zacht blok, ook
  met lijsten en tabellen erin; witruimte i.p.v. scheidingslijnen, geen rand om het
  chatvak. De modelzijbalk is standaard dicht en onthoudt of je hem openzet; het
  venster wordt breder of smaller met de zijbalk, zodat de chat even breed blijft.
  De SCIA/MCP-status staat alleen nog bovenaan Tools > Diagnose; de venstertitel is
  "LLSM" en de welkomstregel is korter. Donker gebruikt iets zachtere teal.

## v0.3.8 — SCIA look, dark mode and VibeModel-style answers (2026-11-10)

### UX
- **Panel looks like a SCIA side panel, with a dark mode.** Grey window chrome, white
  content areas and SCIA's teal as the one accent; a caption strip ("LLSM" + SCIA/MCP
  status), flat buttons, a teal Send button, 9 pt chrome text. The native menu bar is
  replaced by a menu strip inside the window (Windows always paints the native one
  white); Alt+F/V/T still open its menus. **View > Theme**: Light / Dark / Follow
  Windows (default, also follows a Windows switch while the panel runs), remembered in
  `~/.llsm/ui_settings.json` and applied without a restart, tables already in the chat
  and the status pill's current state included. Dialogs (history, providers,
  credentials, diagnose) and the Windows title bar follow the theme. All colours live
  in `conversation/theme.py`; both palettes are checked for WCAG AA text contrast. The
  input placeholder now shows grey italic.
- **Answers render like VibeModel's.** A markdown-lite parser
  (`conversation/markdown_lite.py`) reads headings, nested and numbered lists,
  fenced code, pipe tables, rules, bold/italic/code/links; the panel draws them
  with theme colours in both themes. Tables get a bold header on a fill,
  alternating rows, right-aligned numeric columns (numbers with a unit, grouped
  thousands; `:--`/`--:` wins) and column widths fitted to the pane like a
  browser table, refitted on resize. Over 30 rows: "… nog N rijen" unfolds the
  rest; **Kopiëren** puts the table on the clipboard as tab-separated text for
  Excel. Code blocks are boxed on a tint and fold after 12 of more than 20
  lines; inline code is a pill; headings are smaller and lines get more room.
  Resumed chats go through the same renderer.
- **Activity block per turn.** While the model works, a block above the answer
  lists each tool step with ✓/✗, the first error line and its time (last 8),
  and says "SCIA kan bezig zijn" after 60 s without progress. Afterwards it
  folds to one line ("7 stappen · 48 s", click to expand), or goes away when no
  tool ran. The Claude Code backend now reads the CLI's stream-json output to
  see each tool call; the stored chat and the model's history are unchanged.

### Changed
- **One set of answer rules** (`answer_rules.py`) for the MCP instructions, the
  Claude Code prompt and the Anthropic prompt: the five-line rule plus a table
  for more than 3 items with 2+ attributes, at most 4 columns, units in the
  header cell, and the user's language.
- Tool end events carry `{"ok", "error"}` instead of a bare flag.

## v0.3.7 — Pilot readiness: safe around SCIA, guarded, installable (2026-11-10)

### Added
- **`install.cmd`** installs per user, without administrator rights.
- **`llsm diagnose`** and **Tools > Diagnose…** report on Python, packages,
  SCIA, the licence and the Claude CLI. Licence tokens are read for their
  expiry date only.
- **`llsm bedding --geometry-from export.xml`** takes the piles from a SCIA XML
  export when the `.esa` cannot be read.

### Changed
- **LLSM only stops the SCIA it started.** It no longer closes a SCIA someone
  opened by hand.
- **Dialogs are no longer clicked blindly.** Only SCIA's Win32 licence question
  is answered. Other dialogs, and the Qt licence notices, are reported in the
  tool result within seconds instead of hanging the call;
  `LLSM_ANSWER_LICENCE_NOTICES=1` answers the notices.
- **The chat agent can only use LLSM's own tools** instead of running with all
  permissions; it has no shell or file tools.
- **The local MCP server needs a token on every request** and refuses browsers.
- Every MCP tool result carries a short `state` block, and the model is asked
  to answer in five lines with units on every number.

- pythonnet stays below 3.1, the range LLSM is tested on.

### Fixed
- `test_credentials.py` no longer depends on API keys in the environment.

## v0.3.6 — Beddings on existing SCIA models (2026-11-09)

### Added
- **`llsm bedding preview|apply`** puts soil beddings from a layer table (CSV
  or JSON) on the piles of a saved `.esa`, without chat or LLM credentials.
  Accepts kh, Ménard modulus or line stiffness, each with an explicit unit.
  Writes a new `<model>_llsm-NN.esa`, reads it back and reports `ok` only when
  every spring matches. Refuses piles that already carry other line supports
  unless `--allow-existing`, and catches a diameter given in mm. Reads Excel
  CSV files, and warns about stretches of a pile that no layer covers.
- **MCP tools `bedding_preview` and `bedding_apply`** over the same code.
- **`llsm.scia.esa_file`** reads piles and line supports from a saved model,
  checked against the object counts SCIA logs in the file.
  **`llsm.scia.esa_xml`** runs SCIA's XML update on a temporary copy and refuses
  when SCIA is running or the model is open.

## v0.3.5 — XML route spike for existing SCIA models (2026-11-09)

### Added
- **Route spike for editing existing SCIA models** (`phase0/xml_route/`). On a
  copy of a real kademuur model, SCIA's XML update adds line supports to
  existing piles by name, and pile geometry can be read from the saved file.
  Stiffness in the XML is N/m². Decision and open points in
  `docs/verify/phase0-route.md`; no product feature yet.

### Changed
- **Plan reordered around existing models and beddings**
  (`docs/09-plan-v0.4-existing-models.md`), after the first colleague replies.
- **`refresh_from_scia` description** no longer says the C# plugin is required
  to read a model the OpenAPI did not build.

### Fixed
- **Credentials wizard:** a failed login now shows its error instead of
  raising `NameError` in the deferred UI callback.

## v0.3.4 — Beam result extraction TypeError fix (2026-05-07)

### Fixed
- **Beam result extraction TypeError.** `_load_beam_result` in
  `src/llsm/scia/tools.py` assigned the raw `System.Guid` to
  `ResultKey.CaseId`, which threw `TypeError: System.Guid value cannot be
  converted to SCIA.OpenAPI.ApiGuid` because pythonnet does not invoke the
  implicit Guid → ApiGuid conversion on property assignment. Restored the
  explicit `SciaApiGuid(case_obj.Id)` wrap. The deferred Layer-2 v24
  GetDsId/ToString lookup miss is unaffected — `LoadResult` may still
  return `None` on v24, but no longer crashes with `TypeError`. See
  `docs/06-phase0-results.md` for Layer-2 background.

## v0.3.3 — Markdown rendering in chat panel (2026-05-05)

### UX
- **Chat panel renders markdown.** Assistant replies (and transcript
  replay) used to show `**bold**`, headings and `- bullets` as raw
  text in the Tk `Text` widget. Added a small inline parser that
  styles `**bold**`, `` `code` ``, `# / ## / ###` headings and
  `- / * / •` bullets via stacked Tk tags, keeping the role's
  foreground colour and only overriding font/background. Code spans
  win on tie so backtick literals containing markdown punctuation
  (e.g. `` `**foo**` ``) render correctly. Italic is intentionally
  omitted to avoid false matches on prose asterisks (`5 * x`,
  `*.py`). `src/llsm/panel.py:_render_markdown_body`,
  `_insert_inline_md`, `_apply_theme` (md_* tags).

## v0.3.2 — SCIA/MCP reliability fixes for long-running tool calls (2026-05-04)

### Reliability
- **MCP async tool execution.** SCIA tool bodies now run in a single-worker
  `ThreadPoolExecutor` instead of directly on FastMCP's asyncio event loop.
  Long calls (`launch_scia` 30–60 s, `push_model` on big models) no longer
  block `/admin/ping`, fixing the watchdog false-positives that were
  force-killing MCP mid-launch. `src/llsm/mcp_server.py:_async_tool`,
  `_TOOL_EXEC`.
- **SCIA session wedge detection.** `SciaSession.submit()` now accepts an
  optional `timeout_s`; on timeout the session is marked `_wedged` and
  every subsequent submit fails fast with the original cause. Stops the
  STA queue from accumulating behind a hung native .NET call (typical
  trigger: `AdmToAdm eErrFail` hanging `push_model` forever). `push_model`
  uses 300 s, `run_analysis` uses 600 s. `src/llsm/scia/session.py`,
  `src/llsm/scia/tools.py`.
- **MCP port-file timeout 10 s → 30 s.** Cold-start of pythonnet + SCIA
  DLL discovery regularly takes 12–20 s on this machine, especially right
  after a `force_kill` while residual SCIA processes are still tearing
  down. The previous 10 s turned a successful restart into a fatal "did
  not bind a port" error. `src/llsm/mcp_supervisor.py:PORT_FILE_TIMEOUT_S`.

### Internal
- Stripped UTF-8 BOM from `src/llsm/__init__.py` and several other source
  files (cosmetic; was tripping `ast.parse` in some test paths).

## v0.3.1 — SCIA tool-use parity for OpenAI / Gemini / OpenAI-compatible (2026-05-04)

### Added
- **Phase B: SCIA tool-use across all providers.** OpenAI, Google Gemini,
  and OpenAI-compatible backends can now drive SCIA the same way the
  Anthropic API and Claude Code backends do — full 14-tool surface
  (new_model, add_material, add_node, add_beam, supports, load groups,
  load cases, line loads, launch_scia, push_model, run_analysis, etc.).
- New `src/llsm/llm/tool_loop.py` — provider-neutral tool dispatch and
  format adapters. Owns `MAX_TOOL_ITERATIONS = 40` (single source of
  truth, was previously a private constant in anthropic_backend) and
  `invoke_tool(name, args, ctx, on_tool_event)`. Provider-format
  adapters: `to_openai_tools()`, `to_gemini_tools()`,
  `extract_*_tool_calls()`, `format_*_tool_result()`. SDK types are
  imported lazily inside each function (CR-1).
- Anthropic backend refactored FIRST to use the shared `invoke_tool`
  helper before adding new providers (B1 ordering: validate the seam
  against a known-working backend).
- Per-conversation **`tools_enabled`** flag on `Conversation` (default
  `True`). Seeded from `PROVIDERS[backend_kind].default_tools_enabled`
  by the panel when creating a new conversation under a different
  provider — so openai-compatible new chats default to tools-off.
  `ConversationStore.create()` takes the flag; `update_tools_enabled()`
  persists user toggles. Existing v0.2.x meta.json files load with
  `True` via the dataclass default + `Conversation.from_dict` filter.
- **Tools menu → "Enable SCIA tools for this chat"** check-button.
  Synced from the active conversation each time the menu opens (via
  postcommand). Toggling forces a backend rebuild on the next chat
  so the new flag takes effect.
- For the openai-compatible backend, the tool-use call wraps a clear
  fallback message when the local server doesn't support OpenAI-style
  tool calls: *"\<host\> doesn't support OpenAI-style tool calls. Disable
  'Enable SCIA tools for this chat' under Tools."* No panel crash.

### Changed
- `MAX_TOOL_ITERATIONS` moved out of `anthropic_backend.py` into
  `tool_loop.py`; both Anthropic and the new backends import from there.
- The new backends' `model_snapshot()` now surfaces the live ADM model
  when `tools_enabled=True` (matches AnthropicBackend behaviour),
  empty 8-key shape otherwise.

### Notes
- Anthropic API backend cancel granularity is unchanged in v0.3.1
  (between-iteration only, `messages.create` non-streaming). Streaming
  upgrade for parity with OpenAI / Gemini / openai-compatible's mid-call
  abort is a deferred follow-up tracked under DD #9 in the plan.
- Headless multi-provider (CLI `--provider openai/gemini/...`) is still
  scoped out — landing in v0.3.2 with `build_backend_headless()`.

## v0.3.0 — multi-provider LLM support + credentials wizard (2026-05-04)

### Added
- **OpenAI** backend (`backend_kind="openai"`, default model `gpt-5`).
  Streaming chat with mid-call cancel. Live `/v1/models` filtered to chat-
  capable families. SDK is an optional extra (`pip install llsm[openai]`).
  `src/llsm/llm/openai_backend.py`.
- **Google Gemini** backend (`backend_kind="gemini"`, default
  `gemini-2.5-pro`). Uses the new `google-genai` SDK. Streaming chat.
  Optional extra (`pip install llsm[gemini]`).
  `src/llsm/llm/gemini_backend.py`.
- **OpenAI-compatible** backend (`backend_kind="openai-compatible"`):
  one backend covers Ollama, LM Studio, llama.cpp server, vLLM, OpenRouter,
  Groq, Together, DeepSeek, Mistral. Configurable `base_url` + optional
  `api_key`. ModelRefs prefix the host (e.g. `[ollama] llama3.1:70b`) so
  they don't collide with cloud providers in the menu.
  `src/llsm/llm/openai_compatible_backend.py`.
- **Provider registry** (`src/llsm/llm/providers.py`) — data-driven specs
  for all five backend kinds. Lazy SDK imports via dotted-path resolve
  (CR-1): importing the registry does NOT pull in `openai`, `google.genai`,
  or `anthropic`. SDKs declared as optional extras.
- **Credential storage** (`src/llsm/llm/credentials.py`) — keyring (Windows
  Credential Manager) primary, DPAPI-encrypted file fallback, env-var
  legacy. Profile-keyed schema (`<provider>:<profile>:<field>`) reserves
  the slot for future named profiles without a migration.
- **Credentials wizard** under Tools → "Set up credentials…" — three-step
  Tk modal: provider → auth method → key/login/base_url. Test button
  validates via a worker thread (UI stays responsive). Subscription-login
  path streams `claude setup-token` output to a scrolling log.
  `src/llsm/conversation/credential_wizard.py`.
- **Manage providers…** dialog with Edit / Remove for each configured
  provider.
- **Cascading Switch Model menu** by provider. Providers with missing SDKs
  show their `sdk_install_hint` inline; providers without configured
  credentials show static fallback or "(set up credentials first)".
- **Cross-provider runtime switching**: picking a model from a different
  provider auto-creates a fresh conversation under that provider after a
  one-time confirm modal ("Don't ask again" suppression in
  `~/.llsm/ui_settings.json`). New chats default-titled
  `"New chat ({display_name})"` until the first user turn auto-titles.
- `ModelCatalog.invalidate(kind)` method called by the wizard's Save
  handler so the next menu cascade re-fetches with the new credential.
- Five-way `--backend` choices on `llsm-panel`
  (`claude-code|api|openai|gemini|openai-compatible`).

### Changed
- Re-exported `concurrent.futures.CancelledError` from `llsm.llm.base`
  and `llsm.llm.providers` (CR-4) so every backend and the panel worker
  catch the same canonical symbol.
- Existing `anthropic_backend.py` and `claude_code_backend.py` grew
  `build_backend(panel)` / `static_models()` registry wrappers (A4d /
  CR-5) so `_ensure_backend` is now a single
  `_resolve(spec.build_backend_path)(panel)` call regardless of kind.
- Auto-title logic recognises both `"New chat"` and provider-tagged
  variants (e.g. `"New chat (OpenAI)"`) so cross-provider auto-new-chats
  also get titled from their first user turn.
- `llsm` CLI now accepts `--provider` but scopes it to `api` only in
  v0.3.0 (the registry factory is panel-coupled; headless construction
  lands in v0.3.2).

### Documentation
- README updated with the provider lineup and install extras.

## v0.2.7 — chat history + recent models (2026-05-03)

### Added
- File menu in the LLSM panel: New Chat (Ctrl+N), Recent Chats (last 10),
  Open Chat History… (Ctrl+H, searchable picker with rename/pin/delete),
  Switch Model (recent first then full backend catalog).
  `src/llsm/conversation/menu.py:FileMenuBuilder`, `HistoryDialog`.
- Click-to-rename conversation title bar showing the active conversation
  title and model. Renders `(unavailable)` when the active model is no
  longer in the backend's catalog.
  `src/llsm/panel.py:_refresh_status_title`, `_on_rename_active_conv`.
- Per-conversation persistence under `~/.llsm/conversations/`:
  `<id>/meta.json` is the source of truth, `index.json` is a derived
  cache (atomic write + rebuild-from-meta on parse failure, mutations
  patch in place rather than re-scanning every meta), `active.json`
  is the one-line active-conv pointer, `transcript.jsonl` is append-only.
  `src/llsm/history/store.py:ConversationStore`.
- `~/.llsm/model_usage.json` tracking last-used model per
  `(backend_kind, model_id)`, capped at 50 entries.
  `src/llsm/history/model_usage.py:ModelUsage`.
- Backend Protocol: `available_models()` on each backend (instance method
  delegates to a module-level function so the catalog can query without
  instantiating, which avoids requiring `ANTHROPIC_API_KEY` just to render
  a menu). `AnthropicBackend.restore_messages()` replays a transcript on
  resume (best-effort: tool_use blocks are not persisted).
  `src/llsm/llm/base.py`, `src/llsm/llm/claude_code_backend.py:available_models`,
  `src/llsm/llm/anthropic_backend.py:available_models`, `restore_messages`.
- One-shot migration from legacy `chat.log` + `mcp.session-id` to the
  new per-conversation layout: imports user/llsm/error lines (SYS lines
  are panel-internal noise and skipped) and unlinks the legacy session-id
  file. Idempotent on re-launch.
  `src/llsm/history/migration.py:migrate_legacy`.

### Changed
- `ConversationStore` is now authoritative for the claude session id.
  `mcp_supervisor.read_session_id` / `write_session_id` /
  `clear_session_id` / `SESSION_ID_FILE` and `McpHandle.session_id` are
  removed; the four panel call sites (`_start_mcp_server` spawn +
  reattach, `_restart_mcp_core`, `_ensure_backend`,
  `_on_session_rotated`) read and write through the store. Rotations are
  pinned to the in-flight conv id rather than the currently-active one,
  so a mid-flight conversation switch can't contaminate the new conv
  with the old conv's rotated session id.
  `src/llsm/mcp_supervisor.py`, `src/llsm/panel.py:_ensure_backend`,
  `_on_session_rotated`.
- `_send` now materialises the backend on the Tk thread and passes the
  reference into the chat worker. Without this, a "New Chat" click
  immediately after sending would cause the worker's `_ensure_backend`
  to construct a backend for the NEW conversation and send the user's
  message into a freshly-created claude session for it.
  `src/llsm/panel.py:_send`, `_chat_thread`.
- Mid-flight conversation switches are guarded by `_inflight_conv_id`.
  Replies that arrive after a switch are not rendered into the now-
  active conv's chat widget, not recorded into its transcript, and a
  discreet sysline notes the discard.
  `src/llsm/panel.py:_dispatch_outbox_event`, `_reply_belongs_to_active`.
- Transcript replay now uses each message's ORIGINAL timestamp instead
  of "now"; `_append` accepts an optional `ts` argument.
  `src/llsm/panel.py:_append`, `_render_replay_message`.

### Internal
- New `llsm.history` package (pure-data layer, no Tk imports, no `llm/`
  imports) and new `llsm.conversation` package (headless
  `ConversationSession` + thin Tk `ConversationView` + `FileMenuBuilder`
  / `HistoryDialog`).
- Shared `now_iso` and `atomic_write_json` in `llsm/history/_io.py`.
- `ModelCatalog` accepts a providers map (`backend_kind -> callable`) at
  construction so the history layer never imports llm modules.
  `src/llsm/history/model_catalog.py`.

## v0.2.6 — UTF-8 panel output (2026-05-03)

### Fixed
- Panel chat no longer mojibakes non-ASCII characters from Claude CLI
  output (em-dash, arrows, minus, etc. showed as `â€"`, `â†'`). Root
  cause: `subprocess.Popen(..., text=True)` on Windows decodes via
  `locale.getpreferredencoding()` (cp1252) while the Claude CLI emits
  UTF-8. Now passes `encoding="utf-8", errors="replace"` explicitly.
  `src/llsm/llm/claude_code_backend.py:_run_once`.

## v0.2.5 — restart-app menu item (2026-05-03)

### Added
- `Tools > Restart app  Ctrl+Shift+R` menu item. Closes the running
  panel cleanly (releases the single-instance mutex, shuts down MCP)
  and spawns a fresh panel process with the same CLI args, so a user
  can apply a code update with one click instead of manually closing
  and relaunching. The respawn happens inside `main()`'s `finally`
  AFTER the mutex release so the child doesn't bounce off
  `ERROR_ALREADY_EXISTS`. Spawned with `DETACHED_PROCESS |
  CREATE_NEW_PROCESS_GROUP` on Windows so the child outlives us with
  no inherited console.
  `src/llsm/panel.py:_on_menu_restart_app`, `main`.

## v0.2.4 — claude session recovery (2026-05-03)

### Fixed
- `ClaudeCodeBackend._is_unknown_session()` now recognises the wording
  used by current `claude` CLI versions: `"No conversation found with
  session ID: ..."`. The previous detector only matched
  `"session not found"` / `"unknown session"` / `"no such session"`,
  so when claude rejected a stale persisted session id, the panel raised
  `RuntimeError: claude exit 1: ...` instead of rotating to a fresh
  session and retrying. Surfaced during a v0.2.2 launch test on a panel
  that resumed an old session id from disk.
  `src/llsm/llm/claude_code_backend.py:_is_unknown_session`.

## v0.2.3 — Double-click launcher (2026-05-03)

### Added
- `LLSM Panel.bat` at the repo root: double-click launcher that `cd`s
  to the repo, verifies `.venv\Scripts\pythonw.exe` exists (with a
  one-line setup hint + `pause` if not), and spawns the panel via
  `start "" pythonw -m llsm.panel %*` so no console window lingers
  and CLI args still pass through. Pin to taskbar or drop into
  `shell:startup` for a one-tap launch.

## v0.2.2 — panel UX overhaul (2026-05-02)

### Added
- Status pill above the chat: live indicator that cycles
  `● Idle` → `◐ Thinking…` → `▶ Running: <tool>(args)` → `● Idle`,
  driven by `tool_start` / `tool_end` / `__done__` events on the existing
  outbox queue. Tool-error flashes `⚠ Error` for 3 s. Implemented as a
  `tk.Label` (not `ttk.Label`) so the bg color renders on Windows
  `vista`/`winnative` themes. `panel.py:_set_pill`.
- Collapsible right-side model sidebar (`ttk.Treeview`) with eight
  pre-populated categories (materials, sections, nodes, beams, supports,
  load groups, load cases, loads). Toggleable via `View → Show Model
  Sidebar`. `panel.py:_build_ui`, `_on_toggle_sidebar`.
- Async sidebar refresh path that keeps the Tk main thread non-blocking
  even when claude-code mode would issue MCP I/O: `_request_sidebar_refresh`
  spawns a daemon thread, the result returns via outbox as a
  `('snapshot_ready', payload)` event, repopulation runs on the Tk thread.
  An `_sidebar_fetch_inflight` flag collapses redundant requests; a
  `_sidebar_fetch_dirty` flag triggers a re-fetch on completion when
  `__done__`s arrived during the in-flight call (avoids one-turn staleness).
  `panel.py:_request_sidebar_refresh`, `_sidebar_fetch_thread`.
- `ModelBuilder.snapshot()` returns the locked 8-key contract dict
  (materials/sections/nodes/beams/supports/load_groups/load_cases/loads),
  walking the live ADM model and tolerating partial state via per-object
  try/except. `scia/builder.py:snapshot`.
- `AnthropicBackend.model_snapshot()` (delegates to `ModelBuilder.snapshot`),
  `AnthropicBackend.cancel()` (no-op for parity with `ClaudeCodeBackend`),
  and an optional `on_tool_event(phase, name, payload)` callback fired
  around every `_invoke_tool` so the panel pill can show live per-tool
  status. `llm/anthropic_backend.py`.
- `ClaudeCodeBackend.model_snapshot()` returns an empty-but-conformant
  schema (degraded mode — accepted in plan since the builder lives in
  the MCP subprocess we can't query directly today).
  `llm/claude_code_backend.py`.
- `[YOU] / [LLSM] / [ERROR] / [SYS]` chat badges with `▎` accent bar,
  per-turn timestamp, role-tinted body color, and `─`-row separator
  between turns. State is never conveyed by color alone — every role and
  pill state has a glyph too (`● ◐ ▶ ⚠ ▎`) so colorblind users and dark
  themes both stay legible. `panel.py:_append`, `_sysline`,
  `_GLYPH_*`, `_THEME_REFERENCE`.
- Auto-grow input (4–10 lines on `<KeyRelease>`) and a greyed
  `"Describe your model... (Enter sends, Shift+Enter newline)"`
  placeholder that hides on focus, restores on blur, and is suppressed
  by `_send` so it never gets accidentally submitted. `panel.py`.

### Changed
- `_drain_outbox` rebuilt for chat-pipeline isolation: each event-kind
  branch is wrapped in its own try/except via `_dispatch_outbox_event`,
  and the `_safe_after(80, self._drain_outbox)` reschedule moved into a
  `finally` block so a misbehaving handler (sidebar, snapshot, pill)
  cannot freeze the chat heartbeat. `panel.py:_drain_outbox`,
  `_dispatch_outbox_event`.
- Theme handling extracted into `_tint()` and `_apply_theme()` helpers.
  `_tint` resolves any Tk color spec (`#hex`, named, symbolic
  `SystemFoo`) via `root.winfo_rgb()` to avoid the silent garbage-output
  trap when `ttk.Style().lookup()` returns symbolic system color names
  on Windows. `_apply_theme` covers BOTH chat tags AND `tk.Text` widget
  surfaces (`background` / `foreground` / `insertbackground`), since
  `tk.Text` does not inherit a `ttk` theme. `panel.py:_tint`,
  `_apply_theme`, `_resolve_rgb`.
- `_append` and `_sysline` now render each turn as a three-line block
  (badge + timestamp / body / separator) instead of a flat
  `"role: text\n\n"`, which is what made the previous chat look like a
  console log. `panel.py`.
- `AnthropicBackend._invoke_tool` emits paired `start`/`end` tool events
  (success, exception, unknown-tool, and not-implemented all symmetric)
  via `_emit_tool_event`. The panel's `_on_tool_event_from_worker`
  bridges these onto the `outbox` queue from the worker thread.
  `llm/anthropic_backend.py`.

### Fixed
- Sidebar category fail-fast: a single corrupt item used to drop every
  later item in the same category while the count label still showed
  the full count. Per-item insert is now isolated by its own try/except.
  `panel.py:_refresh_sidebar_widget`.
- `f'{None:g}'` `TypeError` when a snapshot has explicit `None` numeric
  fields. Added `_num()` helper that collapses missing/None/non-numeric
  inputs to `0.0`. Promoted `_format_sidebar_item` to a `classmethod`.
  `panel.py:_num`, `_format_sidebar_item`.
- Status pill auto-clear race: a 3-second error auto-clear could later
  overwrite a fresh `running:tool` or `thinking` state from the next
  turn. `_set_pill` now cancels any pending auto-clear when the new
  state is anything other than `error`. `panel.py:_set_pill`.
- Sidebar pack-order on toggle: `pack_forget()` followed by `pack(...)`
  appends the slave to the END of the pack order, but `self.history`
  has `fill=BOTH+expand=True` and would have already claimed the cavity
  — the re-shown sidebar was being allocated zero size. Fixed by
  passing `before=self.history` to the re-pack call. `panel.py:_on_toggle_sidebar`.

## v0.2.1 — dev-mode hot-reload (2026-05-02)

### Added
- `llsm-panel --dev` flag for developer hot-reload: watches `src/llsm/`
  for source changes and auto-restarts the MCP server on edits to
  `scia/**` or `mcp_server.py`. Panel-side edits (panel.py, llm/**,
  mcp_supervisor.py) emit a one-line SYS nudge ("restart panel manually")
  debounced per-file so format-on-save doesn't spam chat.log. Off by
  default; opt-in via `pip install -e .[dev]` to pull in the new
  `watchdog` optional dependency. Colleagues running the POC install
  without `[dev]` see a SYS warning and `--dev` becomes a no-op.
- `src/llsm/dev_watcher.py`: standalone `_DevWatcher` with watchdog
  Observer, 500 ms debounce that coalesces rapid save bursts, MCP-busy
  defer (so dev reloads don't fight the existing watchdog), and a
  per-file 30 s nudge cooldown.
- `[project.optional-dependencies] dev = ["watchdog>=4.0"]` in
  `pyproject.toml`.

### Changed
- `panel.py:_auto_restart_mcp` split into a watchdog wrapper plus a
  shared `_restart_mcp_core` body. The dev hot-reload path reuses the
  kill+respawn machinery without consuming the watchdog's per-session
  `MCP_MAX_RESTARTS_PER_SESSION` budget. User/menu-triggered restarts
  continue to count as before.

## v0.1.1 — Persistent MCP server (2026-04-29)

### Added
- Persistent MCP server (`--http` transport) so SCIA Engineer and the in-memory
  ADM model survive between LLM turns. Started once by the panel; the engineer
  can iteratively edit ("now move the support 1 m left") instead of rebuilding
  from scratch.
- Token-gated admin surface on the persistent server: `POST /admin/shutdown`
  (header `X-LLSM-Shutdown-Token`) and `GET /admin/ping`.
- Five edit primitives in `scia/builder.py` exposed as MCP tools:
  `update_node`, `delete_object` (with cascade-blocker reporting),
  `set_line_load_magnitude`, `set_member_cross_section`,
  `set_member_endpoints`.
- `LlsmContext.mesh_dirty` flag: set after every successful push or edit;
  `run_analysis` re-meshes only when dirty (fast path for repeated result
  queries on an unchanged model).
- `mcp_supervisor.py`: panel-side child-process supervisor with stale-cleanup
  (PID-and-cmdline match), atomic port-file polling, and a layered graceful
  shutdown (admin route → CTRL_BREAK_EVENT → terminate).
- Child-process logs at `~/.llsm/mcp.log`; failures surface a tail of the log
  in supervisor error messages.

### Changed
- `mcp_server.py` split tool registration into common vs stdio-only:
  `close_scia` is registered ONLY in stdio mode, hidden from the LLM in HTTP
  mode so it can no longer kill the persistent session.
- `claude_code_backend.py` accepts `mcp_config_json`; when set, every chat
  turn passes `--mcp-config <json> --strict-mcp-config` plus a
  `PERSISTENT_SYSTEM_PROMPT` teaching the LLM to prefer edits over rebuilds
  and to skip `push_model` after edits.
- `panel.py` spawns the MCP supervisor on startup (claude-code backend only),
  hands the live `mcp_config_json` to the backend, and wires
  `WM_DELETE_WINDOW` to a graceful supervisor shutdown.
- Edit-tool wrappers attach SCIA-sync failures as `sync_warning` on the
  success result (rather than raising), so the LLM always sees structured
  output.

### Fixed
- Pipe-buffer deadlock: child stdio now goes to a log file instead of an
  undrained `subprocess.PIPE` (which would have hung the child once the
  buffer filled during a long session).
- `find_dependents` now compares by `Name` string instead of Python
  `is`-identity; pythonnet returns fresh proxies on each managed-attribute
  access, so the previous identity check silently returned `[]` and broke
  the cascade-blocker feature.
- `delete_object` cascade tolerates an already-removed dependent reachable
  through two paths (no longer raises `KeyError` on the second visit).
- `mcp_supervisor.spawn` unconditionally clears `PORT_FILE`/`PID_FILE` after
  `cleanup_stale_server`, so a stray port-file from a previous run can no
  longer make the supervisor return a stale port to the panel.
- Renamed `update_node` failure field `invalidated_beams` → `dependent_beams`
  in `scia/tools.py`, the MCP tool docstring, `INSTRUCTIONS_PERSISTENT`, and
  `PERSISTENT_SYSTEM_PROMPT` (the field is every beam referencing the moved
  node, not just structurally invalid ones — the previous label misled the
  LLM).
- `mcp_config_json` uses compact JSON separators so the value can never carry
  embedded spaces.

### Notes
- Stdio transport (legacy `.mcp.json` flow) is preserved for backward
  compatibility; it still exposes `close_scia`.
- Result extraction (the v24 ApiGuid bug) is still deferred; not addressed
  in this release.
- The direct-API backend (`--backend api`) does not yet expose the new edit
  primitives via `llm/tools.py:TOOL_DEFS` — the persistent-session features
  apply only to the Claude Code backend.
