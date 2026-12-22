# Shpjegimi i projektit: zbulimi i URL-ve phishing nga teksti i URL-së

Ky dokument shpjegon në shqip gjithë projektin: çfarë pyetjeje shtrojmë, nga vijnë të dhënat, çfarë bën secili skedar, çfarë ndodh në secilën pjesë të notebook-ut dhe çfarë gjetëm. Numrat janë nga ekzekutimi i notebook-ut me 50,000 URL më 22.12.2026.

## 1. Pyetja e projektit

**A mund një model të dallojë një URL phishing nga një URL legjitime duke lexuar vetëm tekstin e URL-së?**

Modeli nuk e sheh faqen pas URL-së, as DNS-in, as moshën e domenit. Merr vetëm një varg teksti, p.sh. `https://www.example.com/login`, dhe parashikon:

- `1` = phishing
- `0` = legjitime

Kjo marrëveshje për etiketat vlen kudo në projekt. Dataseti PhiUSIIL përdor të kundërtën (`1` = legjitime), prandaj notebook-u e kthen etiketën një herë në seksionin 2 dhe e kontrollon kthimin.

Dy rregulla të tjera që ndjekim kudo:

- **Vetëm metoda të lëndës:** pandas, grafikë, probabilitet, web scraping, API, përgatitje të dhënash, modele klasike, lineare dhe me pemë, bias/variancë dhe tuning, clustering, PCA. Pa deep learning, pa modele të paratrajnuara, pa embeddings.
- **URL-të phishing janë vetëm tekst.** Asgjë në projekt nuk hap, nuk kërkon dhe nuk zgjidh një URL phishing. Kur shtypen në ekran, shkruhen të "çarmatosura" (`hxxps://example[.]com`) që askush të mos klikojë gabimisht.

## 2. Të dhënat

| Burimi | Për çfarë përdoret | Sasia |
|---|---|---|
| **PhiUSIIL** (UCI, id 967, licencë CC BY 4.0) | trajnim, validim i kryqëzuar dhe testi i mbajtur mënjanë | 235,795 URL: 134,850 legjitime, 100,945 phishing |
| **OpenPhish** (feed publik) | URL phishing për grupin e freskët të testimit | 300 URL më 22.12.2026 |
| **Phishing.Database** (licencë MIT) | URL phishing për grupin e freskët | 24 të reja + 5,000 të zgjedhura rastësisht nga 60,665 aktive |
| **Tranco** (lista e domeneve më të njohura) | URL legjitime për grupin e freskët | faqet kryesore të domeneve të zgjedhura rastësisht nga 10,000 të parat: 2,913 URL nga 532 domene |

Nga PhiUSIIL marrim vetëm dy kolona: URL-në dhe etiketën. Dataseti ka edhe rreth 50 veçori të gatshme, por nuk i përdorim, sepse shumë prej tyre përshkruajnë faqen e shkarkuar, të cilën modeli ynë nuk lejohet ta shohë.

Notebook-u punon me një mostër prej **50,000 URL** (28,646 legjitime, 21,354 phishing) që ruan raportin e klasave. Kurbat e të nxënit (seksioni 8.2) janë të sheshta shumë përpara 50,000, pra më shumë të dhëna do të shtonin vetëm kohë.

## 3. Çfarë ka në repository

| Skedari | Çfarë bën |
|---|---|
| `phishing_url_detection.ipynb` | analiza e plotë, seksionet 1 deri 11, e ruajtur me rezultatet |
| `src/features.py` | ndan URL-në në pjesë dhe llogarit 35 veçoritë |
| `src/collect.py` | mbledh çdo ditë URL të reja phishing dhe legjitime |
| `src/build_fresh.py` | bashkon skedarët e mbledhur në grupin e freskët të testimit |
| `tests/` | 89 teste me pytest për tre modulet; nuk kërkojnë internet |
| `data/raw/` | PhiUSIIL i shkarkuar (nuk ruhet në git) |
| `data/feeds/` | listat e mbledhura, një skedar për burim dhe për ditë |
| `data/processed/fresh_urls.csv` | grupi i freskët i testimit që lexon seksioni 10 |
| `README.md` | përshkrimi zyrtar në anglisht: burimet, licencat, si riprodhohet |

## 4. Veçoritë (features)

`src/features.py` e kthen çdo URL në **35 numra**, të ndarë në katër grupe sipas pjesës së URL-së që lexojnë:

| Grupi | Çfarë lexon | Sa veçori | Shembuj |
|---|---|---|---|
| Format | si është shkruar URL-ja | 2 | `is_https`, `has_www` |
| Host | emrin e hostit, pa `www.` | 15 | gjatësia, numri i nëndomeneve, shifrat, vizat, entropia, a është IP, lloji i TLD-së |
| Path | gjithçka pas hostit | 12 | gjatësia e path-it, numri i segmenteve, parametrat e query-t |
| Whole URL | URL-në pa skemë dhe pa `www.` | 6 | gjatësia totale, numri i pikave, raporti i shifrave, entropia |

Disa shpjegime:

- **Entropia** mat sa "i rastësishëm" duket një tekst. Një host si `xk2q9vz7.com` ka entropi të lartë, një host si `aaaa.com` të ulët.
- **Fjalët e dyshimta** numërojnë fjalë të përgjithshme që faqet phishing i përdorin për t'u dukur zyrtare (`login`, `verify`, `secure`...). Emrat e markave i lamë jashtë me qëllim, që modeli të mos mësojë thjesht një listë markash.
- **Domeni i regjistruar** (`login.shop.example.co.uk` → `example.co.uk`) gjendet me listën e sufikseve publike që vjen brenda paketës `tldextract`, pa asnjë shkarkim.

## 5. Notebook-u, seksion për seksion

**1. Setup.** Importet, cilësimet (`SAMPLE_SIZE = 50_000`, `RANDOM_STATE = 42`) dhe stili i grafikëve. Legjitime është gjithmonë blu, phishing gjithmonë portokalli.

**2. Të dhënat.** Shkarkon PhiUSIIL herën e parë përmes API-së `ucimlrepo` dhe e ruan lokalisht. Mban URL-në dhe etiketën, kthen etiketën, heq 425 URL të përsëritura.

**3. Veçoritë.** Tregon funksionet ndihmëse në disa URL shembull dhe ndërton tabelën `X` me 35 kolona.

**4. Ndarja train/test sipas domenit.** URL-të e të njëjtit domen ngjajnë shumë. Nëse disa bien në trajnim dhe të tjerat në test, modeli testohet në pothuajse-kopje të asaj që ka parë dhe rezultati del tepër i mirë. Prandaj ndarja bëhet sipas **domeneve**: të gjitha URL-të e një domeni shkojnë në të njëjtën anë. Dalin 40,000 URL trajnimi dhe 10,000 testimi, me **0 domene të përbashkëta**. Në të dhënat tona 1,058 domene kanë më shumë se një URL dhe mbajnë 23.9% të të gjitha URL-ve.

**5. Analiza eksploruese dhe probabiliteti.** Vetëm në grupin e trajnimit: balanca e klasave, shpërndarjet e veçorive, tabela me rregullën e Bayes-it, korrelacionet. Nënseksioni **5.6** është më i rëndësishmi i projektit, shih pikën 6 më poshtë.

**6. PCA dhe clustering.** Shohim veçoritë e hostit pa etiketat. Dy komponentët e parë mbajnë 58.2% të variancës; duhen 6 për 90%. K-means me k = 2 ka pastërti 0.739: një grup është pothuajse vetëm phishing (6,716 phishing, 74 legjitime), tjetri është i përzier.

**7. Modelet.** Krahasojmë shtatë modele me validim të kryqëzuar të grupuar: baseline, k-NN, naive Bayes, regresion logjistik, pemë vendimi, random forest, gradient boosting. Në 7.3 shohim që ndarja e grupuar ka rëndësi: me ndarje të zakonshme F1 del rreth 0.025 më i lartë (p.sh. random forest 0.764 kundrejt 0.738). Ky është fryrja që shmang grupimi.

**8. Bias/variancë, tuning dhe testi.** Kurba e validimit për thellësinë e pemës, kurbat e të nxënit, kërkimi i hiperparametrave, zgjedhja e modelit, pragu i vendimit dhe më në fund testi i mbajtur mënjanë.

**9. Auditimi i shkurtoreve.** Pesë kontrolle që tregojnë çfarë ka mësuar në të vërtetë secili model.

**10. Grupi i freskët i testimit.** Të dy modelet testohen në URL që i mblodhëm vetë, nga burime të tjera.

**11. Përfundimet.** Një tabelë me numrat kryesorë dhe qelizat që i shkruan ekipi.

## 6. Gjetja kryesore: dataseti ka një "shkurtore"

Në PhiUSIIL **çdo URL legjitime është shkruar në të njëjtën formë**: `https://www.` plus emri i hostit, pa asgjë pas tij. Vetëm 1.1% e URL-ve phishing janë shkruar kështu.

Kjo do të thotë se një model mund t'i ndajë klasat pa ditur asgjë për phishing-un. I mjafton të dallojë mënyrën si është shkruar lista e URL-ve legjitime. Një veçori e tillë quhet **shkurtore** (shortcut): funksionon në këtë dataset dhe dështon në URL të mbledhura ndryshe.

Prova:

| Çfarë | Rezultati |
|---|---|
| Rregulli me një rresht "phishing, përveç nëse shkruhet `https://www.host`" | F1 0.9948 në test |
| Model vetëm me `is_https` dhe `has_www` | F1 0.9874 |
| Model me të 35 veçoritë | F1 0.9964, 0 alarme të rreme |
| I njëjti model, URL legjitime me `http://` në vend të `https://` | 100% shënohen si phishing |
| I njëjti model, URL legjitime pa `www.` | 100% shënohen si phishing |
| I njëjti model, URL phishing të rishkruara si `https://www.host` | kap vetëm 40.8% (nga 99.3%) |

Pra rezultati 0.996 nuk është zbulim phishing-u. Është zbulim formati.

## 7. Dy modelet

Për këtë arsye, në seksionin 5.6 (vetëm me të dhënat e trajnimit, para se të trajnohet ndonjë model) fiksojmë dy grupe veçorish:

- **Modeli kryesor** lexon vetëm **15 veçoritë e hostit**. Emri i hostit është e vetmja pjesë e URL-së që ndryshon lirshëm në të dyja klasat.
- **Modeli me të gjitha veçoritë** (35) mbahet si shembull paralajmërues, për të treguar çfarë do të kishte ndodhur pa këtë kontroll.

Çmimi: modeli kryesor nuk e sheh path-in, ku një URL phishing shpesh mban prova. Por të dhënat nuk mund t'i mësojnë modelit si duket një path legjitim, sepse nuk kanë asnjë.

Veçoritë "Whole URL" llogariten pa skemën dhe pa `www.`. Përndryshe `url_length` do të ishte 12 karaktere më e gjatë për çdo URL që nis me `https://www.`, dhe modeli do ta gjente formatin nga gjatësia.

## 8. Rezultatet

**Krahasimi i modeleve** (F1, validim i kryqëzuar i grupuar):

| Modeli | Veçoritë e hostit | Të 35 veçoritë |
|---|---|---|
| Gradient boosting | 0.751 | 0.996 |
| Regresion logjistik | 0.746 | 0.996 |
| k-NN | 0.742 | 0.983 |
| Random forest | 0.738 | 0.995 |
| Pemë vendimi | 0.725 | 0.994 |
| Naive Bayes | 0.568 | 0.995 |

Kur edhe naive Bayes arrin 0.995, detyra është bërë tepër e lehtë për t'u besuar.

**Zgjedhja e modelit.** Pas tuning-ut, pesë modelet janë brenda 0.743 dhe 0.753, ndërsa devijimi standard midis fold-eve është 0.023. Diferenca është më e vogël se zhurma, prandaj rregulli ynë zgjedh më të thjeshtin: **regresionin logjistik**.

**Modeli kryesor në testin e mbajtur mënjanë (PhiUSIIL):**

| Metrika | Vlera |
|---|---|
| F1 | 0.758 |
| Recall (sa phishing kap) | 67.4% |
| Alarme të rreme (URL legjitime të shënuara) | 7.9% |
| Saktësia e balancuar | 0.798 |
| ROC AUC | 0.850 |

**Në grupin e freskët të testimit** (URL të mbledhura nga ne):

| Modeli | Alarme të rreme | Recall | Saktësia e balancuar | ROC AUC |
|---|---|---|---|---|
| Modeli kryesor (host) | 14.3% | 79.0% | 0.823 | 0.873 |
| Modeli me të gjitha veçoritë | 91.1% | 99.2% | 0.541 | 0.925 |
| Modeli host + path | 85.0% | 95.1% | 0.551 | 0.599 |

Modeli kryesor mbetet i dobishëm edhe në URL-të e freskëta: kap 79.0% të URL-ve phishing, ndërsa alarmet e rreme rriten nga 7.9% në 14.3%. Modeli me të gjitha veçoritë shënon si phishing pothuajse çdo URL legjitime, sepse faqet reale nuk shkruhen të gjitha si `https://www.host`.

Modeli me të gjitha veçoritë e ruan ROC AUC të lartë, sepse ende u jep URL-ve phishing pikë më të larta se atyre legjitime. Por pothuajse të gjitha pikët e tij bien mbi pragun 0.5, prandaj në praktikë ai shënon pothuajse çdo URL.

**Pse nuk përdorim F1 në grupin e freskët.** Grupi i freskët ka 70.7% phishing. Një rregull që shënon çdo URL si phishing merr aty F1 0.828, pa ditur asgjë. Prandaj lexojmë metrika që nuk varen nga përzierja e klasave: alarmet e rreme, recall, saktësinë e balancuar dhe ROC AUC.

## 9. Përgjigjja e pyetjes

Po, pjesërisht. Vetëm nga emri i hostit një model i thjeshtë kap rreth dy të tretat e URL-ve phishing me rreth 8% alarme të rreme. Në URL të mbledhura sot nga burime të tjera modeli mbetet i dobishëm: kap 79.0% të phishing-ut me 14.3% alarme të rreme. Kjo është shumë më mirë se rastësia (ROC AUC 0.85), por jo e mjaftueshme për t'u përdorur e vetme.

Rezultati 0.996 që duket në fillim nuk është i vërtetë: ai mat si është shkruar dataseti.

## 10. Kufizimet

- Modeli kryesor nuk e lexon path-in, sepse PhiUSIIL nuk ka URL legjitime me path.
- Grupi i freskët është mbledhur në një ditë të vetme dhe ka rreth 2.4 herë më shumë phishing se legjitime.
- URL-të legjitime të freskëta vijnë nga faqe shumë të njohura (Tranco top 10,000), jo nga faqe të vogla.
- Pothuajse gjysma e faqeve Tranco që provuam (450 nga 1,000 përpjekje) nuk u lexuan dot (robots.txt i palexueshëm ose që nuk lejon, gabime HTTP), pra mostra legjitime nuk është plotësisht e rastësishme.
- Etiketat e PhiUSIIL i marrim siç janë. Disa URL "phishing" të shkruara si faqe normale mund të jenë faqe të komprometuara ose gabime etiketimi.

## 11. Si ekzekutohet

Nga dosja kryesore e projektit:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest
.venv/bin/jupyter nbconvert --to notebook --execute --inplace phishing_url_detection.ipynb --ExecutePreprocessor.timeout=7200
```

Ekzekutimi i notebook-ut zgjat rreth 9 minuta në një kompjuter me 16 bërthama. Për të mbledhur URL të reja dhe për të rindërtuar grupin e freskët:

```bash
.venv/bin/python src/collect.py       # rreth 30 minuta
.venv/bin/python src/build_fresh.py
```

## 12. Çfarë mbetet për ekipin

- **Qelizat "Team:" në notebook** (21 pyetje në 19 qeliza). Janë pyetje që i përgjigjemi vetë me fjalët tona, duke u mbështetur në rezultatet që shfaqen sipër secilës.
- **Emrat në tabelën e ndarjes së punës** në `README.md` (të dhëna / veçori dhe analizë e pambikëqyrur / modele dhe vlerësim).
- **Gradient boosting.** Nëse nuk është bërë në lëndë, vendosni `USE_GRADIENT_BOOSTING = False` në qelizën e cilësimeve dhe ekzekutoni përsëri. Modeli i zgjedhur nuk ndryshon.
- **OpenPhish.** Kushtet e përdorimit nuk lejojnë t'ua kalosh të dhënat palëve të treta. Para se repository të bëhet publik, duhet vendosur nëse skedari i OpenPhish dhe rreshtat e tij në `fresh_urls.csv` hiqen nga git.
- **Mbledhja ditore.** Sa më shumë ditë të mblidhen URL, aq më i madh dhe më i besueshëm bëhet grupi i freskët.

## 13. Pyetje që mund të na bëhen

**Pse nuk përdorët modelin me F1 0.996?**
Sepse nuk mat phishing-un. Mjafton t'i heqësh `www.` një URL-je legjitime dhe ai e shënon si phishing. Në URL-të e freskëta shënon pothuajse çdo faqe legjitime.

**Pse ndarja bëhet sipas domenit?**
Që modeli të mos testohet në URL të domeneve që i ka parë gjatë trajnimit. Me ndarje të zakonshme F1 del rreth 0.025 më i lartë, dhe ajo diferencë është rrjedhje e të dhënave.

**Pse regresion logjistik dhe jo gradient boosting, që ka F1 më të lartë?**
Diferenca është 0.007, ndërsa zhurma midis fold-eve është 0.023. Kur modelet nuk dallohen, zgjedhim më të thjeshtin dhe më të lehtin për t'u shpjeguar.

**A ka rrjedhje të dhënash (data leakage)?**
Midis trajnimit dhe testit jo: asnjë domen i përbashkët, dublikatat hiqen para ndarjes, shkallëzimi dhe PCA përshtaten vetëm në trajnim, pragu zgjidhet nga parashikime jashtë fold-it. Rrjedhja e vërtetë ishte në vetë datasetin, përmes formatit të URL-ve, dhe modeli kryesor nuk e lexon atë.

**Çfarë do të bënit me më shumë kohë?**
Do të mblidhnim URL legjitime me path nga shumë ditë, që modeli të mund të mësonte edhe nga path-i, dhe do ta trajnonim në të dhëna ku të dyja klasat shkruhen njësoj.
