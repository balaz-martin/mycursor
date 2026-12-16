\# Version History (Changelog) – MyCursor for NVDA



All significant changes in the \*\*MyCursor\*\* project are documented in this file.



### [2.8.0] - 2026-12-16

* **OCR as the main mode:** MyCursor now reads the window with Windows OCR as soon as it is turned on. `Ctrl + F5` switches between OCR and non-OCR mode, `F5` refreshes the map in the current mode.
* **Window maximizing:** The window is maximized before scanning when it allows it, and returns to its original size when MyCursor is turned off.
* **Transparent windows:** The content of the window itself is captured, so windows behind it no longer show through into the text. Menus and drop-downs of the same application are added to the image.
* **More accurate OCR:** The image is enlarged before recognition and the mouse targets the real position of each word.
* **Icons in OCR:** Named buttons without visible text are added to the OCR map from the accessibility interface.
* **Clearer non-OCR mode:** Wrapper, repeated and unnamed elements are left out. Long texts and rows are split into shorter parts.
* **Fixes:** Switching windows discards the old map, Enter, arrows and Escape work in the search dialog, automatic change tracking and a write to freed memory during slow scans were fixed.

\### \[2.7.0] - 2026-10-28

\### Added / Optimized

\* \*\*Viewport Clipping:\*\* The C++ engine now filters elements in real-time, processing only those located within the visible area of the window or monitor. This completely eliminates crashes and timeouts on giant, complex web pages with thousands of elements.

\* \*\*`AutomationElementMode\_None` Mode:\*\* Maximizes the speed of out-of-process communication with Windows UIAutomation.

\* \*\*Element Safety Limit:\*\* Added a hard cap on the maximum number of elements (`MAX\_SPATIAL\_ITEMS` set to 1500) to prevent memory overflow and freezes on the addon.



\## \[2.6.3] - 2026-10-23

\### Changed

\* \*\*Metadata and Manifest:\*\* Removed duplicate author name in the addon description (`manifest.ini`) and added a direct link to the project's GitHub repository.

\* \*\*Installer Encoding:\*\* Unified character set conversion in the build script using Unicode escape sequences for 100% compatibility with older Windows PowerShell versions (5.1).



\---



\## \[2.6.1 / 2.6.2] - 2026-10-23

\### Added

\* \*\*Automatic OCR Refresh After Interaction:\*\* When clicking the mouse or scrolling the wheel (`PageUp` / `PageDown`) in Windows OCR mode, the screen automatically rescans after 250 ms while preserving the current cursor position.

\* \*\*OCR Map Protection:\*\* Blocked unwanted overwriting of the active OCR grid by background C++ UIA thread events.



\### Changed

\* \*\*Cleaner Speech Output:\*\* Removed the intrusive `(OCR)` label after each recognized text block when reading the screen.



\---



\## \[2.6.0] - 2026-10-23

\### Added

\* \*\*Native Windows OCR Integration:\*\* Complete transition to internal NVDA modules (`contentRecog.uwpOcr` and `screenBitmap`). Direct conversion of recognized words into a 2D spatial grid with conversion to real monitor coordinates.

\* \*\*Automatic OCR Fallback:\*\* If both the C++ UIA engine and the backup Python scanner return zero elements in a purely graphical window, the addon automatically triggers an OCR scan.

\* \*\*Reading Values in C++ Engine:\*\* Added the `UIA\_ValueValuePropertyId` property to `IUIAutomationCacheRequest` – MyCursor now reads not only the element name but also its current value in edit fields and combo boxes.

\* \*\*Engine Diagnostics:\*\* The `F9` key now announces which engine generated the current map (\*C++ DLL acceleration\*, \*Basic mode\*, or \*Windows OCR\*) in addition to coordinates and line.



\---



\## \[2.5.x] - 2026-10-23

\### Changed

\* \*\*Project Renaming:\*\* The addon was officially renamed from the working title \*JawsCursor\* to \*\*MyCursor\*\* (including changes to internal paths and automatic uninstallation of the old folder).

\* \*\*Licensing:\*\* The project was transitioned under the open-source \*\*GNU General Public License v3.0 (GPLv3)\*\* license.



\### Fixed

\* Fixed voice feedback when manually triggering an OCR scan via the `Ctrl + Shift + F5` shortcut (immediate announcement of \*"OCR started"\*).



\---



\## \[2.0.0] - Architecture with C++ Acceleration

\### Added

\* \*\*Native C++ Spatial Engine (`spatial\_engine\_x64.dll` / `x86.dll`):\*\* Lightning-fast UIAutomation tree capture in a single inter-process call using `BuildUpdatedCache` in a separate MTA thread.

\* \*\*Real-time Change Monitoring:\*\* Implemented `WinEventHook` with 80ms debouncing for automatic 2D grid updates upon window redraw.

\* \*\*Dynamic DLL Unlocking:\*\* Copying the library to a temporary directory with the process PID and releasing it via `FreeLibrary` upon exit or plugin reload.



\---



\## \[1.0.0] - Initial Release (Basic 2D Navigation)

\### Added

\* Basic 2D spatial grid grouping elements into visual lines by the `Y` coordinate and sorting them from left to right by the `X` coordinate.

\* Movement by lines, elements, words, and individual characters with system mouse cursor synchronization.

\* \*\*Invisible MyCursor\*\* mode, cursor routing (`Route`), mouse clicking, \*\*Drag \& Drop\*\* support, pixel micro-movement, text search (`Ctrl + F` / `F3`), and block copying to the clipboard (`F8`).

