# Historie verzí (Changelog) – MyCursor for NVDA

Všechny významné změny v projektu **MyCursor** jsou zdokumentovány v tomto souboru.

### [2.8.0] - 2026-12-16

* **OCR jako hlavní režim:** MyCursor po zapnutí rovnou čte okno pomocí Windows OCR. `Ctrl + F5` přepíná mezi režimem OCR a režimem bez OCR, `F5` obnoví mapu v aktuálním režimu.
* **Maximalizace okna:** Okno se před skenem maximalizuje, pokud to umožňuje, a po vypnutí MyCursoru se vrátí do původní velikosti.
* **Průhledná okna:** Snímá se obsah samotného okna, takže do textu neprosvítají okna za ním. Nabídky a rozbalovací seznamy stejné aplikace se do snímku doplní.
* **Přesnější OCR:** Obraz se před rozpoznáním zvětšuje a myš míří na skutečnou polohu slova.
* **Ikony v OCR:** Pojmenovaná tlačítka bez viditelného textu se do OCR mapy doplní z rozhraní přístupnosti.
* **Přehlednější režim bez OCR:** Vynechávají se obalové, opakované a nepojmenované prvky. Dlouhé texty a řádky se dělí na kratší části.
* **Opravy:** Přepnutí okna zahodí starou mapu, v okně hledání fungují Enter, šipky i Escape, opraveno automatické sledování změn a zápis do uvolněné paměti při pomalém skenu.

### [2.7.0] - 2026-10-28
### Přidáno / Optimalizováno
* **Viewport Clipping (Ořez na viditelnou oblast):** C++ jádro nyní v reálném čase filtruje prvky a zpracovává pouze ty, které se nacházejí ve viditelné oblasti okna nebo monitoru. Tím zcela eliminuje pády a timeouty na obřích a složitých webových stránkách s tisíci prvky.
* **Mód `AutomationElementMode_None`:** Maximalizuje rychlost meziprocesové komunikace s rozhraním Windows UIAutomation.
* **Bezpečnostní limit prvků:** Přidán pevný strop (`MAX_SPATIAL_ITEMS` na 1500 prvků), který zabraňuje přetečení paměti a zamrznutí doplňku.
## [2.6.3] - 2026-10-23
### Upraveno
* **Metadata a manifest:** Odstraněna duplicita jména autora v popisu doplňku (`manifest.ini`) a doplněn přímý odkaz na GitHub repozitář projektu.
* **Kódování instalátoru:** Sjednocen převod znakových sad v sestavovacím skriptu pomocí Unicode escape sekvencí pro 100% kompatibilitu se staršími verzemi Windows PowerShell (5.1).

---

## [2.6.1 / 2.6.2] - 2026-10-23
### Přidáno
* **Automatická obnova OCR po interakci:** Při kliknutí myší nebo rolování kolečkem (`PageUp` / `PageDown`) v režimu Windows OCR se obrazovka po 250 ms automaticky znovu naskenuje se zachováním aktuální pozice kurzoru.
* **Ochrana OCR mapy:** Zablokováno nechtěné přepisování aktivní OCR mřížky událostmi z C++ UIA vlákna na pozadí.

### Upraveno
* **Čistší hlasový výstup:** Odstraněn rušivý štítek `(OCR)` za každým rozpoznaným blokem textu při čtení obrazovky.

---

## [2.6.0] - 2026-10-23
### Přidáno
* **Nativní integrace Windows OCR:** Kompletní přechod na interní moduly NVDA (`contentRecog.uwpOcr` a `screenBitmap`). Přímý převod rozpoznaných slov do 2D prostorové mřížky s přepočtem na reálné souřadnice monitoru.
* **Automatický OCR fallback:** Pokud C++ UIA engine i záložní Python skener vrátí v čistě grafickém okně nulový počet prvků, doplněk automaticky spustí OCR sken.
* **Čtení hodnot v C++ enginu:** Do `IUIAutomationCacheRequest` přidána vlastnost `UIA_ValueValuePropertyId` – MyCursor nyní v editačních polích a rozbalovacích seznamech čte nejen název prvku, ale i jeho aktuální hodnotu.
* **Diagnostika enginu:** Klávesa `F9` nově kromě souřadnic a řádku ohlásí i to, který engine aktuální mapu vygeneroval (*C++ DLL akcelerace*, *Základní režim* nebo *Windows OCR*).

---

## [2.5.x] - 2026-10-23
### Změněno
* **Přejmenování projektu:** Doplněk byl oficiálně přejmenován z pracovního názvu *JawsCursor* na **MyCursor** (včetně změny interních cest a automatického odinstalování staré složky).
* **Licencování:** Projekt převeden pod otevřenou licenci **GNU General Public License v3.0 (GPLv3)**.

### Opraveno
* Opravena zpětná hlasová vazba při ručním vyvolání OCR skenu klávesovou zkratkou `Ctrl + Shift + F5` (okamžité ohlášení *„Spuštěno OCR“*).

---

## [2.0.0] - Architektura s C++ akcelerací
### Přidáno
* **Nativní C++ Spatial Engine (`spatial_engine_x64.dll` / `x86.dll`):** Bleskové snímání stromu UIAutomation v jediném meziprocesovém volání pomocí `BuildUpdatedCache` v odděleném MTA vlákně.
* **Sledování změn v reálném čase:** Implementován `WinEventHook` s 80ms debouncingem pro automatickou aktualizaci 2D mřížky při překreslení okna.
* **Dynamické odemykání DLL:** Kopírování knihovny do dočasného adresáře s PID procesu a uvolňování přes `FreeLibrary` při ukončení či reloadu pluginu.

---

## [1.0.0] - První verze (Základní 2D navigace)
### Přidáno
* Základní 2D prostorová mřížka seskupující prvky do vizuálních řádků podle souřadnice `Y` a řadící je zleva doprava podle souřadnice `X`.
* Pohyb po řádcích, prvcích, slovech a jednotlivých znacích se synchronizací systémového kurzoru myši.
* Režim **Neviditelný MyCursor**, přitahování kurzorů (`Route`), klikání myší, podpora **Drag & Drop**, mikropohyb po pixelech, vyhledávání textu (`Ctrl + F` / `F3`) a blokové kopírování do schránky (`F8`).