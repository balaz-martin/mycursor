\# MyCursor for NVDA



\*\*MyCursor\*\* je pokročilý doplněk pro odečítač obrazovky \*\*NVDA\*\*, který přináší plnohodnotnou emulaci \*\*JAWS kurzoru\*\* (2D prostorovou navigaci) s nativní akcelerací a vestavěným optickým rozpoznáváním textu (OCR).



Umožňuje číst obrazovku počítače po skutečných vizuálních řádcích (zleva doprava bez ohledu na DOM nebo strom přístupnosti), pohybovat se po slovech a znacích s okamžitou synchronizací systémové myši, provádět Drag \& Drop operace, blokově označovat text a pracovat i s dříve zcela nepřístupnými grafickými okny.



\* \*\*Autor:\*\* Martin Baláž

\* \*\*GitHub repozitář:\*\* \[balaz-martin/mycursor](https://github.com/balaz-martin/mycursor)

\* \*\*Licence:\*\* GNU General Public License v3.0 (GPLv3)

\* \*\*Kompatibilita:\*\* NVDA 2019.3 až 2026.x+ (podpora x86 i x64)



\---



\## Proč MyCursor vznikl? (Koncepce)



Standardní navigace v NVDA využívá \*\*prohlížecí kurzor (Review Cursor)\*\*, který se pohybuje po stromové struktuře prvků (UIA / MSAA / IA2). Moderní webové stránki, tabulky nebo specifické aplikace ale často vrací prvky v chaotickém pořadí podle toho, jak je vývojáři nakódovali, nikoliv podle toho, jak reálně vypadají na monitoru.



\*\*MyCursor\*\* tento problém řeší odlišně:

1\. \*\*Plošný 2D model (Screen Flattening):\*\* Obrazovka nebo aktivní okno se naskenuje, prvky se seskupí podle vertikální souřadnice `Y` (do vizuálních řádků) a seřadí se zleva doprava podle souřadnice `X`.

2\. \*\*Přímá vazba na systémovou myš:\*\* Každý krok kurzoru fyzicky posune ukazatel myši na přesné souřadnice daného znaku či prvku, což umožňuje přirozené klikání, kontextové nabídky, rolování i přetahování (`Drag \& Drop`).



\---



\## Architektura řešení (Jak to funguje uvnitř)



Projekt je rozdělený na výkonnostní vrstvy, aby NVDA ani při složitých aplikacích nezamrzalo:



1\. \*\*Nativní C++ jádro (`spatial\_engine\_x64.dll` / `x86.dll`):\*\*

&#x20;  \* Využívá rozhraní \*\*Microsoft UIAutomation\*\* a dávkové kešování (`IUIAutomationCacheRequest`) k získání `Name`, `Value` i souřadnic všech prvků okna v jediném meziprocesovém volání za zlomek sekundy.

&#x09;

&#x20;  \* Obsahuje asynchronní sledovací vlákno s \*\*WinEventHookem\*\* a chytrým \*Debouncingem\* (80 ms), které na pozadí sleduje překreslování okna a automaticky aktualizuje 2D mapu bez nutnosti ručního zásahu.

&#x20;  \* Běží v odděleném MTA vlákně, čímž zcela eliminuje riziko zablokování hlavního vlákna NVDA.

2\. \*\*Nativní Windows OCR podpora:\*\*

&#x20;  \* Pro čistě grafická okna, hry nebo staré aplikace, které nevrací text přes UIA, využívá vestavěné jádro NVDA (`contentRecog.uwpOcr` + `screenBitmap`).

&#x20;  \* Po stisku klávesové zkratky nebo automaticky v prázdném okně provede bleskový OCR sken, převede pixely na reálné souřadnice a umožní plnohodnotnou 2D navigaci. Po kliknutí myší se OCR mapa automaticky v tichosti přenačte.

3\. \*\*Python Global Plugin (`\_\_init\_\_.py`):\*\*

&#x20;  \* Spravuje dynamické přebírání klávesových zkratek (`bindGesture`), takže šipky po aktivaci MyCursoru ovládají 2D mřížku a po návratu do PC kurzoru fungují normálně v systému.



\---



\## Kompletní přehled klávesových zkratek



\### Správa režimů

| Klávesová zkratka | Akce |

| :--- | :--- |

| \*\*`NumPad Mínus`\*\* | Přepíná \*\*MyCursor\*\* / \*\*PC kurzor\*\* |

| \*\*`Shift + NumPad Mínus`\*\* | Zapne \*\*Neviditelný MyCursor\*\* (2D čtení bez pohybu myši) |

| \*\*`NVDA + NumPad Mínus`\*\* | Přitáhne MyCursor k aktuálnímu PC kurzoru (focusu) |

| \*\*`NVDA + NumPad Plus`\*\* | Přitáhne PC kurzor (fokus) k aktuální pozici MyCursoru |

| \*\*`Escape`\*\* | Okamžitý návrat do PC kurzoru |



\### Pohyb po 2D mřížce

| Klávesová zkratka | Akce |

| :--- | :--- |

| \*\*`Šipka nahoru / dolů`\*\* | Další / předchozí vizuální řádek |

| \*\*`Šipka vlevo / vpravo`\*\* | Pohyb po jednotlivých znacích |

| \*\*`Ctrl + Šipka vlevo / vpravo`\*\* | Pohyb po slovech na řádku |

| \*\*`Tab / Shift + Tab`\*\* | Další / předchozí interaktivní prvek na řádku |

| \*\*`Home / End`\*\* | Začátek / konec aktuálního vizuálního řádku |

| \*\*`Ctrl + Home / End`\*\* | Skok na začátek / konec celého okna |



\### Klikání a myš

| Klávesová zkratka | Akce |

| :--- | :--- |

| \*\*`NumPad Lomeno (/)`\*\* nebo \*\*`Enter`\*\* | Levý klik (dvojitý stisk = dvojklik) |

| \*\*`Shift + Enter`\*\* | Vynucený dvojklik |

| \*\*`Mezerník (Space)`\*\* | Pokusí se provést nativní přístupnostní akci prvku (`doAction`), jinak klikne myší |

| \*\*`NumPad Krát (\*)`\*\* nebo \*\*`Applications`\*\* | Pravý klik (kontextové menu) |

| \*\*`Ctrl + NumPad Krát`\*\* | Prostřední klik kolečkem myši |

| \*\*`Ctrl + NumPad Lomeno`\*\* | \*\*Drag \& Drop zámek\*\* (stiskne a drží levé tlačítko, šipkami přetáhneš, dalším stiskem pustíš) |

| \*\*`PageUp / PageDown`\*\* | Rolování kolečkem myši nahoru / dolů pod kurzorem |

| \*\*`Alt + Šipky`\*\* | Mikropohyb myši o 1 pixel (s `Alt + Shift + Šipky` o 10 pixelů) |



\### Vyhledávání a OCR

| Klávesová zkratka | Akce |

| :--- | :--- |

| \*\*`Ctrl + F`\*\* | Vyhledat text v aktuální 2D mapě |

| \*\*`F3 / Shift + F3`\*\* | Najít další / najít předchozí výskyt |

| \*\*`Shift + Šipky`\*\* | Označování textu z 2D mapy |

| \*\*`F8`\*\* | Blokové označení (1. stisk = kotva, 2. stisk = zkopíruje blok do schránky) |

| \*\*`Ctrl + C`\*\* | Zkopírovat označený text (nebo text aktuálního prvku) |

| \*\*`F9`\*\* | Ohlásí pozici (řádek, prvek, souřadnice, aktivní engine) |

| \*\*`Ctrl + F5`\*\* | Přepne režim OCR / bez OCR |

| \*\*`Ctrl + Shift + F5`\*\* | Spustí Windows OCR sken obrazovky |

| \*\*`F5`\*\* | Ruční obnova 2D mapy |



\---



\## Roadmapa do budoucna

\* \*\*Podpora více jazyků (Multilang Support):\*\* Lokalizace hlášek a rozhraní do dalších jazyků.

\* \*\*Nastavení v menu NVDA:\*\* Vlastní grafický panel v nastavení NVDA pro úpravu chování kurzoru a parametrů.



\---



\## Historie verzí (Changelog)

### [2.8.0] - 2026-12-16

* **OCR jako hlavní režim:** MyCursor po zapnutí rovnou čte okno pomocí Windows OCR. `Ctrl + F5` přepíná mezi režimem OCR a režimem bez OCR, `F5` obnoví mapu v aktuálním režimu.
* **Maximalizace okna:** Okno se před skenem maximalizuje, pokud to umožňuje, a po vypnutí MyCursoru se vrátí do původní velikosti.
* **Průhledná okna:** Snímá se obsah samotného okna, takže do textu neprosvítají okna za ním. Nabídky a rozbalovací seznamy stejné aplikace se do snímku doplní.
* **Přesnější OCR:** Obraz se před rozpoznáním zvětšuje a myš míří na skutečnou polohu slova.
* **Ikony v OCR:** Pojmenovaná tlačítka bez viditelného textu se do OCR mapy doplní z rozhraní přístupnosti.
* **Přehlednější režim bez OCR:** Vynechávají se obalové, opakované a nepojmenované prvky. Dlouhé texty a řádky se dělí na kratší části.
* **Opravy:** Přepnutí okna zahodí starou mapu, v okně hledání fungují Enter, šipky i Escape, opraveno automatické sledování změn a zápis do uvolněné paměti při pomalém skenu.

[2.7.0] - 2026-10-28
Přidáno / Optimalizováno
Viewport Clipping (Ořez na viditelnou oblast): C++ jádro nyní v reálném čase filtruje prvky a zpracovává pouze ty, které se nacházejí ve viditelné oblasti okna nebo monitoru. Tím zcela eliminuje pády a timeouty na obřích a složitých webových stránkách s tisíci prvky.
Mód `AutomationElementMode_None`: Maximalizuje rychlost meziprocesové komunikace s rozhraním Windows UIAutomation.
Bezpečnostní limit prvků: Přidán pevný strop (`MAX_SPATIAL_ITEMS` na 1500 prvků), který zabraňuje přetečení paměti a zamrznutí doplňku.
[

\### \[2.6.3] - 2026-10-23

\* Odstraněna duplicita jména autora v popisu doplňku (`manifest.ini`) a doplněn přímý odkaz na GitHub repozitář.

\* Sjednocen převod znakových sad v sestavovacím skriptu pomocí Unicode escape sekvencí pro 100% kompatibilitu se staršími verzemi Windows PowerShell (5.1).



\### \[2.6.1 / 2.6.2] - 2026-10-23

\* Automatická obnova OCR po interakci (kliknutí myší nebo rolování kolečkem) se zachováním pozice kurzoru.

\* Zablokováno nechtěné přepisování aktivní OCR mřížky událostmi z C++ UIA vlákna na pozadí.

\* Odstraněn rušivý štítek `(OCR)` za rozpoznaným textem.



\### \[2.6.0] - 2026-10-23

\* Nativní integrace Windows OCR (`contentRecog.uwpOcr` + `screenBitmap`) s automatickým fallbackem v čistě grafických oknech.

\* Čtení hodnot `UIA\_ValueValuePropertyId` v C++ enginu (editační pole a rozbalovací seznamy).

\* Diagnostika enginu přes klávesu `F9`.



\### \[2.0.0] - Architektura s C++ akcelerací

\* Nativní C++ Spatial Engine (`spatial\_engine\_x64.dll` / `x86.dll`) s dávkovým kešováním a `WinEventHook` sledováním změn v reálném čase.



\### \[1.0.0] - První verze

\* Základní 2D prostorová mřížka, pohyb po řádcích, slovech a znacích se synchronizací systémové myši, Drag \& Drop, vyhledávání a blokové kopírování.



\---



\## Licence



Tento projekt je šířen pod licencí \*\*GNU General Public License v3.0 (GPLv3)\*\*. Podrobnosti naleznete v souboru \[LICENSE](LICENSE).



\*\*Copyright (C) 2026 Martin Baláž. Všechna práva vyhrazena.\*\*

