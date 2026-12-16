\# MyCursor for NVDA



\*\*MyCursor\*\* is an advanced screen reader addon for \*\*NVDA\*\* that provides full emulation of the \*\*JAWS cursor\*\* (2D spatial navigation) with native C++ acceleration and built-in Optical Character Recognition (OCR).



It allows you to read the computer screen by actual visual lines (from left to right regardless of the DOM or accessibility tree), move by words and characters with instant system mouse synchronization, perform Drag \& Drop operations, block-select text, and work with previously completely inaccessible graphical windows.



\* \*\*Author:\*\* Martin Baláž

\* \*\*GitHub Repository:\*\* \[balaz-martin/mycursor](https://github.com/balaz-martin/mycursor)

\* \*\*License:\*\* GNU General Public License v3.0 (GPLv3)

\* \*\*Compatibility:\*\* NVDA 2019.3 to 2026.x+ (x86 and x64 support)



\---



\## Why was MyCursor created? (Concept)



Standard NVDA navigation uses the \*\*Review Cursor\*\*, which moves through the tree structure of elements (UIA / MSAA / IA2). However, modern web pages, tables, or specific applications often return elements in a chaotic order based on how developers coded them rather than how they actually appear on the monitor.



\*\*MyCursor\*\* solves this problem differently:

1\. \*\*Flat 2D Model (Screen Flattening):\*\* The screen or active window is scanned, elements are grouped by the vertical coordinate `Y` (into visual lines) and sorted from left to right by the `X` coordinate.

2\. \*\*Direct System Mouse Binding:\*\* Each step of the cursor physically moves the mouse pointer to the exact coordinates of a given character or element, enabling natural clicking, context menus, scrolling, and dragging (`Drag \& Drop`).



\---



\## Architecture (How it works internally)



The project is divided into performance layers to prevent NVDA from freezing even in complex applications:



1\. \*\*Native C++ Core (`spatial\_engine\_x64.dll` / `x86.dll`):\*\*

&#x20;  \* Uses the \*\*Microsoft UIAutomation\*\* interface and batch caching (`IUIAutomationCacheRequest`) to retrieve `Name`, `Value`, and coordinates of all window elements in a single inter-process call in a fraction of a second.

&#x20;  \* Features an asynchronous monitoring thread with a \*\*WinEventHook\*\* and smart \*Debouncing\* (80 ms) that monitors window redraws in the background and automatically updates the 2D grid without manual intervention.

&#x20;  \* Runs in a separate MTA thread, completely eliminating the risk of blocking the main NVDA thread.

2\. \*\*Native Windows OCR Support:\*\*

&#x20;  \* For purely graphical windows, games, or older applications that do not return text via UIA, it uses NVDA's built-in core (`contentRecog.uwpOcr` + `screenBitmap`).

&#x20;  \* Upon pressing a shortcut or automatically in an empty window, it performs a lightning-fast OCR scan, converts pixels to real coordinates, and enables full 2D navigation. After a mouse click, the OCR grid is automatically and silently reloaded.

3\. \*\*Python Global Plugin (`\_\_init\_\_.py`):\*\*

&#x20;  \* Manages dynamic gesture overrides (`bindGesture`), so arrow keys control the 2D grid when MyCursor is active and work normally in the system when returning to the PC cursor.



\---



\## Complete Shortcut Overview



\### Mode Management

| Shortcut | Action |

| :--- | :--- |

| \*\*`NumPad Minus`\*\* | Toggles between \*\*MyCursor\*\* and \*\*PC Cursor\*\* |

| \*\*`Shift + NumPad Minus`\*\* | Activates \*\*Invisible MyCursor\*\* (2D reading without mouse movement) |

| \*\*`NVDA + NumPad Minus`\*\* | Routes MyCursor to the current PC cursor (focus) |

| \*\*`NVDA + NumPad Plus`\*\* | Routes the PC cursor (focus) to the current MyCursor position |

| \*\*`Escape`\*\* | Immediate return to the PC cursor |



\### 2D Grid Movement

| Shortcut | Action |

| :--- | :--- |

| \*\*`Up / Down Arrow`\*\* | Next / previous visual line |

| \*\*`Left / Right Arrow`\*\* | Move by individual characters |

| \*\*`Ctrl + Left / Right Arrow`\*\* | Move by words on the line |

| \*\*`Tab / Shift + Tab`\*\* | Next / previous interactive element on the line |

| \*\*`Home / End`\*\* | Beginning / end of the current visual line |

| \*\*`Ctrl + Home / End`\*\* | Jump to the beginning / end of the entire window |



\### Clicking and Mouse

| Shortcut | Action |

| :--- | :--- |

| \*\*`NumPad Divide (/)`\*\* or \*\*`Enter`\*\* | Left click (double press = double click) |

| \*\*`Shift + Enter`\*\* | Forced double click |

| \*\*`Space`\*\* | Attempts to perform the element's native accessibility action (`doAction`), otherwise clicks the mouse |

| \*\*`NumPad Multiply (\*)`\*\* or \*\*`Applications`\*\* | Right click (context menu) |

| \*\*`Ctrl + NumPad Multiply`\*\* | Middle mouse wheel click |

| \*\*`Ctrl + NumPad Divide`\*\* | \*\*Drag \& Drop lock\*\* (presses and holds the left button, drag with arrows, release with another press) |

| \*\*`PageUp / PageDown`\*\* | Scroll mouse wheel up / down under the cursor |

| \*\*`Alt + Arrows`\*\* | Micro-move mouse by 1 pixel (with `Alt + Shift + Arrows` by 10 pixels) |



\### Search and OCR

| Shortcut | Action |

| :--- | :--- |

| \*\*`Ctrl + F`\*\* | Search for text in the current 2D map |

| \*\*`F3 / Shift + F3`\*\* | Find next / find previous occurrence |

| \*\*`Shift + Arrows`\*\* | Select text from the 2D map |

| \*\*`F8`\*\* | Block selection (1st press = anchor, 2nd press = copies block to clipboard) |

| \*\*`Ctrl + C`\*\* | Copy selected text (or current element text) |

| \*\*`F9`\*\* | Announce position (line, element, coordinates, active engine) |

| \*\*`Ctrl + F5`\*\* | Switch between OCR and non-OCR mode |

| \*\*`Ctrl + Shift + F5`\*\* | Run Windows OCR screen scan |

| \*\*`F5`\*\* | Manual refresh of the 2D map |



\---



\## Future Roadmap

\* \*\*Large Website Optimization (Version 2.7):\*\* Viewport clipping and a dedicated C++ thread to eliminate timeouts on large pages.

\* \*\*Multilingual Support:\*\* Localization of messages and interface into other languages.

\* \*\*NVDA Settings Menu:\*\* Custom graphical panel in NVDA settings to adjust cursor behavior and parameters.



\---



\## Version History (Changelog)



### [2.8.0] - 2026-12-16

* **OCR as the main mode:** MyCursor now reads the window with Windows OCR as soon as it is turned on. `Ctrl + F5` switches between OCR and non-OCR mode, `F5` refreshes the map in the current mode.
* **Window maximizing:** The window is maximized before scanning when it allows it, and returns to its original size when MyCursor is turned off.
* **Transparent windows:** The content of the window itself is captured, so windows behind it no longer show through into the text. Menus and drop-downs of the same application are added to the image.
* **More accurate OCR:** The image is enlarged before recognition and the mouse targets the real position of each word.
* **Icons in OCR:** Named buttons without visible text are added to the OCR map from the accessibility interface.
* **Clearer non-OCR mode:** Wrapper, repeated and unnamed elements are left out. Long texts and rows are split into shorter parts.
* **Fixes:** Switching windows discards the old map, Enter, arrows and Escape work in the search dialog, automatic change tracking and a write to freed memory during slow scans were fixed.

\### \[2.7.0] - 2026-10-28

\* Added major optimizations for large websites (Viewport Clipping, `AutomationElementMode\_None`, and element safety limits in the C++ core).



\### \[2.6.3] - 2026-10-23

\* Removed duplicate author name in `manifest.ini` and fixed character set conversion in build scripts using Unicode escape sequences for 100% compatibility with older Windows PowerShell versions (5.1).



\### \[2.6.1 / 2.6.2] - 2026-10-23

\* Automatic OCR refresh after user interaction (mouse click or scroll) while preserving cursor position.

\* Prevented unwanted overwriting of the active OCR grid by background C++ UIA thread events.

\* Removed the intrusive `(OCR)` tag after recognized text blocks.



\### \[2.6.0] - 2026-10-23

\* Native Windows OCR integration (`contentRecog.uwpOcr` + `screenBitmap`) with automatic fallback in pure graphical windows.

\* Reading `UIA\_ValueValuePropertyId` values in the C++ engine (edit fields and combo boxes).

\* Engine diagnostics via the `F9` key.



\### \[2.0.0] - C++ Accelerated Architecture

\* Native C++ Spatial Engine (`spatial\_engine\_x64.dll` / `x86.dll`) with batch caching and real-time `WinEventHook` monitoring.



\### \[1.0.0] - Initial Release

\* Basic 2D spatial grid, navigation by lines, words, and characters with system mouse synchronization, Drag \& Drop, searching, and block copying.



\---



\## License



This project is distributed under the \*\*GNU General Public License v3.0 (GPLv3)\*\*. See the \[LICENSE](LICENSE) file for details.



\*\*Copyright (C) 2026 Martin Baláž. All rights reserved.\*\*

