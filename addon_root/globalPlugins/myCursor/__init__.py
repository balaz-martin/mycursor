# -*- coding: utf-8 -*-
# MyCursor for NVDA (2D prostorová navigace s OCR)
# Autor: Martin Baláž
# Licence: GNU General Public License v3.0 (GPLv3)
# https://github.com/balaz-martin/mycursor
import globalPluginHandler
import ui
import api
import winUser
import mouseHandler
import tones
import ctypes
import _ctypes
from ctypes import wintypes
import os
import re
import shutil
import tempfile
import threading
import time
import wx
import gui
from scriptHandler import script, getLastScriptRepeatCount

try:
	from contentRecog import uwpOcr, RecogImageInfo
	import screenBitmap
	HAS_UWP_OCR = True
except Exception:
	HAS_UWP_OCR = False


class RawSpatialItem(ctypes.Structure):
	_pack_ = 4
	_fields_ = [
		("text", ctypes.c_wchar * 1024),
		("controlType", ctypes.c_int),
		("depth", ctypes.c_int),
		("x", ctypes.c_int),
		("y", ctypes.c_int),
		("width", ctypes.c_int),
		("height", ctypes.c_int),
	]

MAP_INVALIDATED_CALLBACK = ctypes.WINFUNCTYPE(None)

UIA_ROLES = {
	50000: "tlačítko",
	50001: "kalendář",
	50002: "zaškrtávací políčko",
	50003: "rozbalovací pole",
	50004: "editační pole",
	50005: "odkaz",
	50006: "obrázek",
	50007: "položka seznamu",
	50008: "seznam",
	50009: "nabídka",
	50010: "lišta nabídek",
	50011: "položka nabídky",
	50012: "ukazatel průběhu",
	50013: "přepínač",
	50014: "posuvník",
	50015: "táhlo",
	50016: "číselník",
	50017: "stavový řádek",
	50018: "karty",
	50019: "karta",
	50020: "text",
	50021: "panel nástrojů",
	50023: "strom",
	50024: "položka stromu",
	50029: "položka",
	50030: "dokument",
	50031: "tlačítko",
}


# Ovládací prvky, které se doplní do OCR mapy, když na jejich místě OCR nenajde text (ikony apod.).
ICON_CONTROL_TYPES = {50000, 50002, 50003, 50004, 50005, 50011, 50013, 50015, 50019, 50031}

# Prvky, jejichž název už obsahuje text vnořených prvků; vnořené opakování se vynechá.
LABELLED_CONTROL_TYPES = ICON_CONTROL_TYPES | {50007, 50024, 50029}

MAX_CHUNK_CHARS = 80  # nejdelší část textu v režimu bez OCR
MAX_ROW_CHARS = 120  # nejdelší řádek čtený najednou v režimu bez OCR
UIA_DEPTH = 60
UIA_TIMEOUT_MS = 3000
ICON_TIMEOUT_MS = 800  # při OCR se na názvy ikon déle nečeká
MAXIMIZE_DELAY_MS = 450  # animace a překreslení po maximalizaci
MIN_AUTO_REFRESH_S = 0.7

GA_ROOT = 2
GWL_STYLE = -16
WS_MAXIMIZEBOX = 0x00010000
SW_MAXIMIZE = 3
SW_SHOWNOACTIVATE = 4

ENGINE_OCR = "Windows OCR"
ENGINE_CPP = "C++ DLL akcelerace"
ENGINE_BASIC = "Základní režim"

user32 = ctypes.WinDLL("user32")  # vlastní instance, aby se neměnily prototypy sdílené s NVDA
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
for _name in ("IsWindow", "IsZoomed", "IsIconic"):
	getattr(user32, _name).argtypes = [wintypes.HWND]
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]


class SpatialItem:
	def __init__(self, text, roleText, x, y, width, height, word_boxes=None, controlType=0):
		self.text = text
		self.roleText = roleText
		self.controlType = controlType
		self.x = x
		self.y = y
		self.width = max(1, width)
		self.height = max(1, height)
		# Skutečné polohy slov z OCR: (začátek, konec, x, y, šířka, výška)
		self.word_boxes = word_boxes or []
		self.words = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r'\S+', self.full_label)]
		if not self.words:
			self.words = [(0, len(self.full_label), self.full_label)]

	@property
	def full_label(self):
		return f"{self.text} ({self.roleText})" if self.roleText and self.roleText != "text" else self.text

	@property
	def center_x(self):
		return self.x + (self.width // 2)

	@property
	def center_y(self):
		return self.y + (self.height // 2)

	def _word_box_at(self, char_idx):
		for box in self.word_boxes:
			if char_idx < box[1]:
				return box
		return self.word_boxes[-1] if self.word_boxes else None

	def get_char_coords(self, char_idx):
		box = self._word_box_at(char_idx)
		if box:
			start, end, x, y, width, height = box
		else:
			# Popisek typu prvku na obrazovce není, poloha se počítá jen z textu.
			start, end, x, y, width, height = 0, len(self.text), self.x, self.y, self.width, self.height
		total_chars = max(1, end - start)
		clamped_idx = max(0, min(char_idx - start, total_chars - 1))
		return int(x + (clamped_idx + 0.5) * width / total_chars), y + (height // 2)

	def get_click_coords(self, char_idx):
		"""Střed aktuálního slova (OCR), střed prvku, nebo znak, na který uživatel došel."""
		box = self._word_box_at(char_idx)
		if box:
			return box[2] + box[4] // 2, box[3] + box[5] // 2
		if char_idx == 0:
			return self.center_x, self.center_y
		return self.get_char_coords(char_idx)


def clean_text(text):
	"""Odstraní znaky ikonových písem a neviditelné znaky, sjednotí mezery. Konce řádků zachová."""
	text = re.sub("[-​-‏‪-‮⁠-⁩﻿￼]", "", text)
	lines = (re.sub(r"\s+", " ", line).strip() for line in text.splitlines())
	return "\n".join(line for line in lines if line)


def split_text(text, limit=MAX_CHUNK_CHARS):
	"""Rozdělí text na části do zadané délky: po řádcích, větách, čárkách a nakonec po slovech."""
	chunks = []
	for line in text.split("\n"):
		while len(line) > limit:
			window = line[:limit + 1]
			cut = 0
			for pattern in (r"[.!?…:;]\s", r",\s", r"\s"):
				ends = [m.end() for m in re.finditer(pattern, window)]
				if ends and ends[-1] >= limit // 3:
					cut = ends[-1]
					break
			cut = cut or limit
			chunks.append(line[:cut].strip())
			line = line[cut:].strip()
		if line:
			chunks.append(line)
	return chunks


def split_item(item):
	"""Dlouhý prvek nahradí několika kratšími s odhadnutou polohou."""
	chunks = split_text(item.text) or [item.text]
	count = len(chunks)
	total = max(1, sum(len(c) for c in chunks))
	stacked = item.height / count >= 10
	result = []
	done = 0
	for idx, chunk in enumerate(chunks):
		if stacked:
			x, width = item.x, item.width
			y = item.y + item.height * idx // count
			height = item.height // count
		else:
			x = item.x + item.width * done // total
			width = item.width * len(chunk) // total
			y, height = item.y, item.height
		done += len(chunk)
		role = item.roleText if idx == count - 1 else ""
		result.append(SpatialItem(chunk, role, x, y, width, height, controlType=item.controlType))
	return result


def simplify_items(raw):
	"""Z dvojic (SpatialItem, hloubka) v pořadí stromu vynechá prázdné prvky a opakování textu nadřazených."""
	result = []
	ancestors = []  # (hloubka, text, typ)
	for item, depth in raw:
		while ancestors and ancestors[-1][0] >= depth:
			ancestors.pop()
		text = clean_text(item.text)
		interactive = item.controlType in ICON_CONTROL_TYPES
		if not text or (not interactive and not re.search(r"[^\W_]", text)):
			continue
		folded = text.casefold()
		# Ovládací prvek se vynechá, jen když je s nadřazeným totožný; prostý text i jako jeho část.
		repeated = any(
			a_type in LABELLED_CONTROL_TYPES and (folded == a_text or (not interactive and folded in a_text))
			or (not interactive and folded == a_text)
			for _depth, a_text, a_type in ancestors
		)
		ancestors.append((depth, folded, item.controlType))
		if not repeated:
			item.text = text
			result.append(item)
	return result


def add_controls(ocr_items, uia_items, view_area):
	"""Doplní do OCR mapy pojmenované ovládací prvky, na jejichž místě OCR nenašlo text.

	Osamocený znak uvnitř prvku (křížek, písmeno B) je jen ikona, nahradí ho název prvku.
	"""
	words = [(b[2] + b[4] // 2, b[3] + b[5] // 2, it) for it in ocr_items for b in it.word_boxes]
	added, replaced = [], set()
	for it in uia_items:
		if it.controlType not in ICON_CONTROL_TYPES or it.width * it.height > view_area / 4:
			continue
		inside = [o for x, y, o in words if it.x <= x < it.x + it.width and it.y <= y < it.y + it.height]
		if len(inside) > 1 or (inside and len(inside[0].text) > 1):
			continue
		replaced.update(id(o) for o in inside)
		added.append(SpatialItem(
			split_text(it.text)[0], it.roleText, it.x, it.y, it.width, it.height, controlType=it.controlType
		))
	return [o for o in ocr_items if id(o) not in replaced] + added


def group_rows(items):
	"""Složí prvky do vizuálních řádků podle svislých středů."""
	rows = []
	center = height = 0
	for item in sorted(items, key=lambda i: i.center_y):
		if rows and item.center_y - center <= max(4, min(height, item.height) * 0.5):
			row = rows[-1]
			row.append(item)
			center += (item.center_y - center) / len(row)
			height = max(height, item.height)
		else:
			rows.append([item])
			center, height = item.center_y, item.height
	for row in rows:
		row.sort(key=lambda i: i.x)
	return rows


def split_long_rows(rows, limit=MAX_ROW_CHARS):
	result = []
	for row in rows:
		part, length = [], 0
		for item in row:
			size = len(item.full_label) + 3
			if part and length + size > limit:
				result.append(part)
				part, length = [], 0
			part.append(item)
			length += size
		result.append(part)
	return result


class Scan:
	"""Jeden probíhající sken. Platí vždy jen poslední spuštěný."""

	def __init__(self, scan_id, hwnd, ocr, preserve_pos, announce, on_ready):
		self.id = scan_id
		self.hwnd = hwnd
		self.ocr = ocr
		self.preserve_pos = preserve_pos
		self.announce = announce
		self.on_ready = on_ready
		self.area = 0
		self.ocr_items = None
		self.uia_items = None


class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	scriptCategory = "MyCursor"

	_BASE_GESTURES = {
		"kb:numpadMinus": "toggleMyCursor",
		"kb:shift+numpadMinus": "toggleInvisibleCursor",
		"kb:NVDA+numpadMinus": "routeCursorToPc",
		"kb:NVDA+numpadPlus": "routePcToCursor",
	}

	def __init__(self):
		super().__init__()
		self.cursor_mode = False
		self.invisible_mode = False
		self.restriction = "window"
		self.left_mouse_locked = False
		self.active_engine_name = ENGINE_BASIC
		self.ocr_mode = True
		self._suspended = False  # otevřené okno hledání
		self._maximized = []  # okna, která zvětšil MyCursor
		self._map_hwnd = None
		self._scan = None
		self._scan_counter = 0
		self._last_scan_time = 0
		self._timer = None
		self._recognizers = {}
		self._threads = []

		self.grid = []
		self.row_idx = 0
		self.col_idx = 0
		self.char_idx = 0
		self.sel_anchor = None
		self.last_search_query = ""

		self._c_callback = MAP_INVALIDATED_CALLBACK(self._cpp_event_callback)
		self.cpp_engine = None
		self._dll_handle = None
		self._temp_dll = None

		is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
		base_dir = os.path.dirname(__file__)
		dll_name = "spatial_engine_x64.dll" if is_64bit else "spatial_engine_x86.dll"
		dll_candidates = [
			os.path.join(base_dir, dll_name),
			os.path.join(base_dir, "spatial_engine.dll"),
		]
		for src_dll in dll_candidates:
			if os.path.exists(src_dll):
				try:
					temp_dll = os.path.join(tempfile.gettempdir(), f"nvda_my_cursor_{os.getpid()}_{dll_name}")
					shutil.copy2(src_dll, temp_dll)
					self._temp_dll = temp_dll
					self.cpp_engine = ctypes.CDLL(temp_dll)
					self._dll_handle = self.cpp_engine._handle
					self.cpp_engine.InitSpatialEngine.restype = ctypes.c_bool
					self.cpp_engine.CaptureWindowMap.argtypes = [
						wintypes.HWND,
						ctypes.POINTER(ctypes.POINTER(RawSpatialItem)),
						ctypes.c_int,
						ctypes.c_int
					]
					self.cpp_engine.CaptureWindowMap.restype = ctypes.c_int
					self.cpp_engine.FreeSpatialMap.argtypes = [ctypes.POINTER(RawSpatialItem)]
					self.cpp_engine.StartWatching.argtypes = [wintypes.HWND, MAP_INVALIDATED_CALLBACK]
					self.cpp_engine.StopWatching.argtypes = []
					self.cpp_engine.GetViewRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
					self.cpp_engine.GetViewRect.restype = ctypes.c_bool
					self.cpp_engine.CaptureWindowPixels.argtypes = [wintypes.HWND] + [ctypes.c_int] * 4 + [ctypes.c_void_p]
					self.cpp_engine.CaptureWindowPixels.restype = ctypes.c_int
					self.cpp_engine.Upscale2x.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
					self.cpp_engine.Upscale2x.restype = None
					self.cpp_engine.InitSpatialEngine()
					break
				except Exception:
					self.cpp_engine = None
					self._dll_handle = None

		self._bind_base_gestures()

	def _bind_base_gestures(self):
		for key, script_name in self._BASE_GESTURES.items():
			self.bindGesture(key, script_name)

	def terminate(self):
		if self.left_mouse_locked:
			self._release_drag_lock()
		self.cursor_mode = False
		self._cancel_scan()
		self._restore_windows()
		if self.cpp_engine:
			try:
				self.cpp_engine.StopWatching()
			except Exception:
				pass
			for thread in self._threads:
				thread.join(UIA_TIMEOUT_MS / 1000 + 0.5)
			# Knihovnu nelze uvolnit, dokud v ní některé vlákno ještě pracuje.
			if self._dll_handle and not any(t.is_alive() for t in self._threads):
				try:
					_ctypes.FreeLibrary(self._dll_handle)
					os.remove(self._temp_dll)
				except Exception:
					pass
			self.cpp_engine = None
			self._dll_handle = None
		super().terminate()

	def event_foreground(self, obj, nextHandler):
		nextHandler()
		if not self.cursor_mode or self._suspended or self.restriction != "window":
			return
		hwnd = self._foreground_hwnd()
		if hwnd and hwnd != self._map_hwnd:
			# Stará mapa patří jinému oknu, kliknutí podle ní by šlo na špatné místo.
			self.grid = []
			self.sel_anchor = None
			self._build_2d_map(preserve_pos=False, delay=150)

	def _cpp_event_callback(self):
		if self.cursor_mode:
			wx.CallAfter(self._on_map_invalidated)

	def _on_map_invalidated(self):
		# OCR se obnovuje jen po akci uživatele a označený text se pod rukama měnit nesmí.
		if (
			not self.cursor_mode or self._suspended or self.sel_anchor is not None
			or self.active_engine_name == ENGINE_OCR or self._scan
		):
			return
		wait = MIN_AUTO_REFRESH_S - (time.time() - self._last_scan_time)
		self._build_2d_map(preserve_pos=True, delay=max(0, int(wait * 1000)))

	def _activate_cursor_bindings(self):
		bindings = {
			"kb:upArrow": "movePrevRow",
			"kb:downArrow": "moveNextRow",
			"kb:leftArrow": "movePrevChar",
			"kb:rightArrow": "moveNextChar",
			"kb:control+leftArrow": "movePrevWord",
			"kb:control+rightArrow": "moveNextWord",
			"kb:tab": "moveNextItem",
			"kb:shift+tab": "movePrevItem",
			"kb:home": "moveStartOfRow",
			"kb:end": "moveEndOfRow",
			"kb:control+home": "moveTopLeft",
			"kb:control+end": "moveBottomRight",
			"kb:numpadDivide": "leftClickOrDoubleClick",
			"kb:enter": "activateOrClickItem",
			"kb:shift+enter": "doubleClickItem",
			"kb:space": "invokeDefaultAction",
			"kb:numpadMultiply": "rightClick",
			"kb:applications": "rightClick",
			"kb:shift+f10": "rightClick",
			"kb:control+numpadMultiply": "middleClick",
			"kb:control+numpadDivide": "toggleDragLock",
			"kb:pageUp": "scrollUp",
			"kb:pageDown": "scrollDown",
			"kb:alt+leftArrow": "pixelLeft",
			"kb:alt+rightArrow": "pixelRight",
			"kb:alt+upArrow": "pixelUp",
			"kb:alt+downArrow": "pixelDown",
			"kb:alt+shift+leftArrow": "pixelLeftFast",
			"kb:alt+shift+rightArrow": "pixelRightFast",
			"kb:alt+shift+upArrow": "pixelUpFast",
			"kb:alt+shift+downArrow": "pixelDownFast",
			"kb:shift+leftArrow": "selectPrevChar",
			"kb:shift+rightArrow": "selectNextChar",
			"kb:shift+control+leftArrow": "selectPrevWord",
			"kb:shift+control+rightArrow": "selectNextWord",
			"kb:shift+upArrow": "selectPrevRow",
			"kb:shift+downArrow": "selectNextRow",
			"kb:f8": "markSelectionBlock",
			"kb:control+c": "copySelection",
			"kb:control+f": "findTextDlg",
			"kb:f3": "findNext",
			"kb:shift+f3": "findPrev",
			"kb:f9": "announcePosition",
			"kb:NVDA+r": "toggleRestriction",
			"kb:f5": "refreshMap",
			"kb:control+f5": "toggleOcrMode",
			"kb:control+shift+f5": "forceOcrScan",
			"kb:escape": "exitCursorMode",
		}
		for key, script_name in bindings.items():
			self.bindGesture(key, script_name)

	def _deactivate_cursor_bindings(self):
		if self.left_mouse_locked:
			self._release_drag_lock()
		self.clearGestureBindings()
		self._bind_base_gestures()

	def _foreground_hwnd(self):
		hwnd = user32.GetForegroundWindow()
		return (user32.GetAncestor(hwnd, GA_ROOT) or hwnd) if hwnd else None

	def _maximize(self, hwnd):
		"""Zvětší okno, pokud to dovoluje. Vrátí True, když se bude překreslovat."""
		if (
			not hwnd or user32.IsZoomed(hwnd) or user32.IsIconic(hwnd)
			or not user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_MAXIMIZEBOX
			or hwnd in self._maximized  # uživatel si ho mezitím zmenšil sám
		):
			return False
		self._maximized.append(hwnd)
		user32.ShowWindowAsync(hwnd, SW_MAXIMIZE)
		return True

	def _restore_windows(self):
		for hwnd in self._maximized:
			if user32.IsWindow(hwnd) and user32.IsZoomed(hwnd):
				user32.ShowWindowAsync(hwnd, SW_SHOWNOACTIVATE)
		self._maximized = []

	def _cancel_scan(self):
		if self._timer:
			self._timer.Stop()
			self._timer = None
		self._scan = None

	def _build_2d_map(self, preserve_pos=False, announce=False, on_ready=None, delay=0):
		"""Naplánuje nový sken. Výsledek přijde později do _finish_scan."""
		previous = self._scan
		self._cancel_scan()
		if not self.cursor_mode:
			return
		if previous:
			# Nahrazený sken ještě neskončil, jeho hlášení nesmí zapadnout.
			preserve_pos = preserve_pos and previous.preserve_pos
			announce = announce or previous.announce
			on_ready = on_ready or previous.on_ready
		hwnd = self._foreground_hwnd() if self.restriction == "window" else None
		self._map_hwnd = hwnd
		if self._maximize(hwnd):
			delay = max(delay, MAXIMIZE_DELAY_MS)
		self._scan_counter += 1
		self._scan = Scan(
			self._scan_counter, hwnd, self.ocr_mode and HAS_UWP_OCR, preserve_pos, announce, on_ready
		)
		if delay:
			self._timer = wx.CallLater(delay, self._start_scan, self._scan)
		else:
			self._start_scan(self._scan)

	def _start_scan(self, scan):
		self._timer = None
		if scan is not self._scan:
			return
		if not self.cpp_engine:
			if scan.ocr:
				scan.uia_items = []
				self._recognize(scan, self._capture_pixels(scan.hwnd))
			else:
				self._on_uia_ready(scan, [])
			return
		self._threads = [t for t in self._threads if t.is_alive()]
		thread = threading.Thread(target=self._scan_worker, args=(scan, scan.ocr), name="MyCursorScan", daemon=True)
		self._threads.append(thread)
		thread.start()

	def _scan_worker(self, scan, ocr):
		"""Běží mimo hlavní vlákno, aby pomalá aplikace nezablokovala NVDA."""
		if ocr:
			try:
				pixels = self._capture_pixels(scan.hwnd)
			except Exception:
				pixels = None
			wx.CallAfter(self._recognize, scan, pixels)
		items = []
		# Názvy ikon z celé obrazovky by trvaly příliš dlouho, doplňují se jen u okna.
		if scan.hwnd or not ocr:
			try:
				items = simplify_items(self._capture_uia(scan.hwnd, ICON_TIMEOUT_MS if ocr else UIA_TIMEOUT_MS))
			except Exception:
				items = []
		wx.CallAfter(self._on_uia_ready, scan, items)

	def _capture_uia(self, hwnd, timeout):
		buf_ptr = ctypes.POINTER(RawSpatialItem)()
		count = self.cpp_engine.CaptureWindowMap(hwnd, ctypes.byref(buf_ptr), UIA_DEPTH, timeout)
		if count <= 0 or not buf_ptr:
			return []
		try:
			result = []
			for i in range(count):
				raw = buf_ptr[i]
				role = UIA_ROLES.get(raw.controlType, "")
				item = SpatialItem(
					raw.text, role, raw.x, raw.y, raw.width, raw.height, controlType=raw.controlType
				)
				result.append((item, raw.depth))
			return result
		finally:
			self.cpp_engine.FreeSpatialMap(buf_ptr)

	def _capture_pixels(self, hwnd):
		"""Vrátí (body, vlevo, nahoře, šířka, výška, zvětšení, jednobarevný), nebo None."""
		rect = wintypes.RECT()
		if self.cpp_engine:
			if not self.cpp_engine.GetViewRect(hwnd, ctypes.byref(rect)):
				return None
		else:
			rect.right, rect.bottom = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
			if hwnd:
				window = wintypes.RECT()
				user32.GetWindowRect(hwnd, ctypes.byref(window))
				rect.left, rect.top = max(0, window.left), max(0, window.top)
				rect.right, rect.bottom = min(rect.right, window.right), min(rect.bottom, window.bottom)
		left, top = rect.left, rect.top
		# OCR Windows přijme obrázek nejvýše 10 000 bodů široký a vysoký.
		width, height = min(rect.right - left, 10000), min(rect.bottom - top, 10000)
		if width <= 10 or height <= 10:
			return None
		if not self.cpp_engine:
			pixels = screenBitmap.ScreenBitmap(width, height).captureImage(left, top, width, height)
			return pixels, left, top, width, height, 1, False
		pixels = (ctypes.c_ubyte * (width * height * 4))()
		status = self.cpp_engine.CaptureWindowPixels(hwnd, left, top, width, height, pixels)
		if not status:
			return None
		scale = 1
		if status > 0 and max(width, height) <= 2600:
			# Drobné písmo čte OCR výrazně lépe z dvojnásobku; na větších obrazovkách bývá písmo velké.
			scaled = (ctypes.c_ubyte * (width * height * 16))()
			self.cpp_engine.Upscale2x(pixels, width, height, scaled)
			pixels, scale = scaled, 2
		return pixels, left, top, width, height, scale, status < 0

	def _recognize(self, scan, captured):
		if scan is not self._scan:
			return
		if not captured:
			self._ocr_failed(scan, "Chyba při snímání OCR")
			return
		pixels, left, top, width, height, scale, blank = captured
		if blank:
			self._ocr_failed(scan, "Snímek okna je prázdný. Pokud je zapnutá clona obrazovky, vypněte ji")
			return
		scan.area = width * height
		try:
			recognizer = uwpOcr.UwpOcr()
			# Souřadnice přepočítává _convert_ocr, které zvládne i monitory se zápornou polohou.
			img_info = RecogImageInfo(0, 0, width * scale, height * scale, 1)

			def _on_ocr_result(result):
				wx.CallAfter(self._on_ocr_ready, scan, result, left, top, scale)

			# Odkaz drží objekt i obrázek naživu, dokud je rozpoznávání používá.
			self._recognizers[scan.id] = (recognizer, pixels)
			recognizer.recognize(pixels, img_info, _on_ocr_result)
		except Exception:
			self._recognizers.pop(scan.id, None)
			self._ocr_failed(scan, "Chyba při spuštění OCR")

	def _on_ocr_ready(self, scan, result, left, top, scale):
		# Uvolnit až se zpožděním, vlákno OCR po předání výsledku ještě uklízí.
		wx.CallLater(1000, self._recognizers.pop, scan.id, None)
		if scan is not self._scan:
			return
		if isinstance(result, Exception) or not hasattr(result, "data"):
			self._ocr_failed(scan, "OCR se nezdařilo")
			return
		scan.ocr_items = self._convert_ocr(result.data, left, top, scale)
		self._finish_ocr(scan)

	def _convert_ocr(self, lines, left, top, scale):
		items = []
		for line in lines:
			cluster = []
			for word in line:
				text = clean_text(word.get("text") or "").replace("\n", " ")
				if not text:
					continue
				x = left + int(word.get("x", 0) / scale)
				y = top + int(word.get("y", 0) / scale)
				width = max(1, int(word.get("width", 10) / scale))
				height = max(1, int(word.get("height", 10) / scale))
				# Velká mezera odděluje samostatné prvky, například položky nabídky.
				if cluster and x - (cluster[-1][1] + cluster[-1][3]) > max(12, 1.2 * max(height, cluster[-1][4])):
					items.append(self._item_from_words(cluster))
					cluster = []
				cluster.append((text, x, y, width, height))
			if cluster:
				items.append(self._item_from_words(cluster))
		return items

	def _item_from_words(self, words):
		boxes = []
		pos = 0
		for text, x, y, width, height in words:
			boxes.append((pos, pos + len(text), x, y, width, height))
			pos += len(text) + 1
		x = min(w[1] for w in words)
		y = min(w[2] for w in words)
		right = max(w[1] + w[3] for w in words)
		bottom = max(w[2] + w[4] for w in words)
		return SpatialItem(" ".join(w[0] for w in words), "", x, y, right - x, bottom - y, boxes)

	def _ocr_failed(self, scan, message):
		"""Když OCR nejde použít, mapa se postaví bez něj."""
		if scan.announce:
			ui.message(message)
		scan.ocr_items = []
		self._finish_ocr(scan)

	def _on_uia_ready(self, scan, items):
		if scan is not self._scan:
			return
		scan.uia_items = items
		if scan.ocr:
			self._finish_ocr(scan)
			return
		engine = ENGINE_CPP
		if not items:
			items, engine = self._fallback_items(scan), ENGINE_BASIC
		if not items and HAS_UWP_OCR and not scan.preserve_pos:
			# Okno nic nehlásí, zbývá OCR.
			scan.ocr = True
			self._start_scan(scan)
			return
		self._finish_scan(scan, items, engine)

	def _fallback_items(self, scan):
		raw = []
		root = api.getForegroundObject() if scan.hwnd else api.getDesktopObject()
		self._collect_fallback_objects(root, raw, depth=0, max_depth=5)
		return simplify_items(raw)

	def _finish_ocr(self, scan):
		if scan.ocr_items is None or scan.uia_items is None:
			return
		if scan.ocr_items:
			self._finish_scan(scan, add_controls(scan.ocr_items, scan.uia_items, scan.area), ENGINE_OCR)
		elif scan.uia_items:
			self._finish_scan(scan, scan.uia_items, ENGINE_CPP)
		else:
			self._finish_scan(scan, self._fallback_items(scan), ENGINE_BASIC)

	def _finish_scan(self, scan, items, engine):
		previous = self._current_item() if scan.preserve_pos else None
		self._scan = None
		self._last_scan_time = time.time()
		if previous and not items:
			# Obnova téhož okna se nezdařila (aplikace neodpověděla včas), dosavadní mapa zůstává.
			if scan.announce:
				self._speak_current("row")
			return
		self.active_engine_name = engine
		self.sel_anchor = None
		if engine != ENGINE_OCR:
			items = [part for item in items for part in split_item(item)]
		self._finalize_grid(items, split_rows=engine != ENGINE_OCR)
		if previous and self.grid:
			self._jump_to_nearest_coords(previous.center_x, previous.center_y, previous.text)
		else:
			self.row_idx = self.col_idx = self.char_idx = 0
		if scan.on_ready:
			scan.on_ready()
		elif scan.announce:
			self._speak_current("row")

	def _finalize_grid(self, items, split_rows):
		unique = {}
		for item in items:
			unique.setdefault((item.text, item.x // 4, item.y // 4), item)
		rows = group_rows(unique.values())
		self.grid = split_long_rows(rows) if split_rows else rows

	def _jump_to_nearest_coords(self, target_x, target_y, text=None):
		"""Přejde na nejbližší prvek; při obnově mapy dá přednost blízkému se stejným textem."""
		best = None
		for r_idx, row in enumerate(self.grid):
			for c_idx, item in enumerate(row):
				# Vzdálenost od okraje prvku (uvnitř nula), při shodě rozhodne vzdálenost od středu.
				dist = max(item.x - target_x, 0, target_x - item.x - item.width)
				dist += max(item.y - target_y, 0, target_y - item.y - item.height)
				dist += (abs(item.center_x - target_x) + abs(item.center_y - target_y)) / 100
				if text is not None and item.text != text:
					dist += 40
				if best is None or dist < best[0]:
					best = (dist, r_idx, c_idx)
		if not best:
			return
		_dist, self.row_idx, self.col_idx = best
		curr = self._current_item()
		if curr.text != text:
			self.char_idx = 0
		self.char_idx = min(self.char_idx, max(0, len(curr.full_label) - 1))

	def _collect_fallback_objects(self, obj, items_list, depth=0, max_depth=5):
		if depth > max_depth or not obj:
			return
		try:
			loc = obj.location
			has_children = obj.firstChild is not None
			if depth > 0 and loc and loc.width > 0 and loc.height > 0:
				is_giant_container = has_children and (loc.height > 200 and loc.width > 600)
				if not is_giant_container:
					name = (obj.name or "").strip()
					val = (obj.value or "").strip()
					combined = f"{name}: {val}" if (name and val and name != val) else (name or val)
					if combined:
						role_text = getattr(obj.role, "displayString", "")
						items_list.append((
							SpatialItem(combined, role_text, loc.left, loc.top, loc.width, loc.height), depth
						))
			child = obj.firstChild
			while child:
				self._collect_fallback_objects(child, items_list, depth + 1, max_depth)
				child = child.next
		except Exception:
			pass

	def _current_item(self):
		if not self.grid or self.row_idx >= len(self.grid):
			return None
		row = self.grid[self.row_idx]
		if not row or self.col_idx >= len(row):
			return None
		return row[self.col_idx]

	def _move_mouse_to_current_pos(self, force=False):
		item = self._current_item()
		if not item:
			return None
		if self.invisible_mode and not force:
			return item.get_char_coords(self.char_idx)
		x, y = item.get_char_coords(self.char_idx)
		winUser.setCursorPos(x, y)
		return (x, y)

	def _speak_current(self, mode="item"):
		item = self._current_item()
		if not item:
			ui.message("Načítám" if self._scan else "Prázdné okno")
			return
		self._move_mouse_to_current_pos(force=False)
		if mode == "row":
			current_row = self.grid[self.row_idx]
			ui.message(" | ".join([i.full_label for i in current_row]))
		elif mode == "item":
			ui.message(item.full_label)
		elif mode == "word":
			for start, end, word in item.words:
				if start <= self.char_idx < end:
					ui.message(word)
					return
			ui.message(item.words[-1][2])
		elif mode == "char":
			label = item.full_label
			if 0 <= self.char_idx < len(label):
				ch = label[self.char_idx]
				ui.message("mezera" if ch == " " else ch)

	def _step_char(self, direction):
		item = self._current_item()
		if not item:
			return False
		label_len = len(item.full_label)
		if direction > 0:
			if self.char_idx < label_len - 1:
				self.char_idx += 1
				return True
			elif self.col_idx < len(self.grid[self.row_idx]) - 1:
				self.col_idx += 1
				self.char_idx = 0
				return True
		else:
			if self.char_idx > 0:
				self.char_idx -= 1
				return True
			elif self.col_idx > 0:
				self.col_idx -= 1
				self.char_idx = len(self._current_item().full_label) - 1
				return True
		tones.beep(400, 30)
		return False

	def _step_word(self, direction):
		item = self._current_item()
		if not item:
			return False
		curr_w_idx = 0
		for idx, (start, end, _) in enumerate(item.words):
			if start <= self.char_idx < end:
				curr_w_idx = idx
				break
		if direction > 0:
			if curr_w_idx < len(item.words) - 1:
				self.char_idx = item.words[curr_w_idx + 1][0]
				return True
			elif self.col_idx < len(self.grid[self.row_idx]) - 1:
				self.col_idx += 1
				self.char_idx = 0
				return True
		else:
			if curr_w_idx > 0:
				self.char_idx = item.words[curr_w_idx - 1][0]
				return True
			elif self.col_idx > 0:
				self.col_idx -= 1
				prev_item = self._current_item()
				self.char_idx = prev_item.words[-1][0]
				return True
		tones.beep(400, 30)
		return False

	def _step_row(self, direction):
		if not self.grid:
			return False
		new_row = self.row_idx + direction
		if 0 <= new_row < len(self.grid):
			self.row_idx = new_row
			self.col_idx = min(self.col_idx, len(self.grid[self.row_idx]) - 1)
			self.char_idx = 0
			return True
		tones.beep(150, 40)
		return False

	def _watch_changes(self):
		if self.cpp_engine:
			try:
				hwnd = self._foreground_hwnd() if self.restriction == "window" else None
				self.cpp_engine.StartWatching(hwnd, self._c_callback)
			except Exception:
				pass

	def _enable_cursor_mode(self, invisible=False, on_ready=None):
		self.cursor_mode = True
		self.invisible_mode = invisible
		self.grid = []
		self._activate_cursor_bindings()
		self._build_2d_map(announce=True, on_ready=on_ready)
		self._watch_changes()

	def _disable_cursor_mode(self):
		self.cursor_mode = False
		self._cancel_scan()
		if self.cpp_engine:
			try:
				self.cpp_engine.StopWatching()
			except Exception:
				pass
		self._deactivate_cursor_bindings()
		self._restore_windows()

	@script(description="Přepne mezi PC kurzorem a MyCursor", gesture="kb:numpadMinus")
	def script_toggleMyCursor(self, gesture):
		if not self.cursor_mode or self.invisible_mode:
			ui.message("MyCursor")
			self._enable_cursor_mode(invisible=False)
		else:
			self._disable_cursor_mode()
			ui.message("PC kurzor")

	@script(description="Aktivuje Neviditelný MyCursor", gesture="kb:shift+numpadMinus")
	def script_toggleInvisibleCursor(self, gesture):
		ui.message("Neviditelný MyCursor")
		self._enable_cursor_mode(invisible=True)

	@script(description="Přitáhne MyCursor k aktuálnímu PC kurzoru", gesture="kb:NVDA+numpadMinus")
	def script_routeCursorToPc(self, gesture):
		if not self.cursor_mode:
			self._enable_cursor_mode(invisible=False, on_ready=self._route_to_focus)
		elif self._scan:
			self._scan.on_ready = self._route_to_focus
		else:
			self._route_to_focus()

	def _route_to_focus(self):
		focus = api.getFocusObject()
		loc = focus.location if focus else None
		if loc and loc.width > 0:
			self._jump_to_nearest_coords(loc.left + loc.width // 2, loc.top + loc.height // 2)
			ui.message("MyCursor u PC kurzoru")
			self._speak_current("item")
		else:
			ui.message("Zaměřený prvek nemá souřadnice na obrazovce")

	@script(description="Přitáhne PC kurzor k aktuální pozici MyCursoru", gesture="kb:NVDA+numpadPlus")
	def script_routePcToCursor(self, gesture):
		if not self.cursor_mode or not self.grid:
			ui.message("Nejprve aktivujte MyCursor")
			return
		coords = self._move_mouse_to_current_pos(force=True)
		if coords:
			x, y = coords
			try:
				obj = api.getDesktopObject().objectFromPoint(x, y)
				if obj:
					obj.setFocus()
			except Exception:
				pass
		self._disable_cursor_mode()
		ui.message("PC kurzor přitažen k MyCursoru")

	def script_exitCursorMode(self, gesture):
		self._disable_cursor_mode()
		ui.message("PC kurzor")

	def script_moveNextRow(self, gesture):
		self.sel_anchor = None
		self._step_row(1)
		self._speak_current("row")

	def script_movePrevRow(self, gesture):
		self.sel_anchor = None
		self._step_row(-1)
		self._speak_current("row")

	def script_moveNextChar(self, gesture):
		self.sel_anchor = None
		self._step_char(1)
		self._speak_current("char")

	def script_movePrevChar(self, gesture):
		self.sel_anchor = None
		self._step_char(-1)
		self._speak_current("char")

	def script_moveNextWord(self, gesture):
		self.sel_anchor = None
		self._step_word(1)
		self._speak_current("word")

	def script_movePrevWord(self, gesture):
		self.sel_anchor = None
		self._step_word(-1)
		self._speak_current("word")

	def script_moveNextItem(self, gesture):
		self.sel_anchor = None
		if not self.grid:
			return
		if self.col_idx < len(self.grid[self.row_idx]) - 1:
			self.col_idx += 1
			self.char_idx = 0
			self._speak_current("item")
		elif self._step_row(1):
			self.col_idx = 0
			self.char_idx = 0
			self._speak_current("item")

	def script_movePrevItem(self, gesture):
		self.sel_anchor = None
		if not self.grid:
			return
		if self.col_idx > 0:
			self.col_idx -= 1
			self.char_idx = 0
			self._speak_current("item")
		elif self._step_row(-1):
			self.col_idx = len(self.grid[self.row_idx]) - 1
			self.char_idx = 0
			self._speak_current("item")

	def script_moveStartOfRow(self, gesture):
		self.sel_anchor = None
		if not self.grid:
			return
		self.col_idx = 0
		self.char_idx = 0
		self._speak_current("item")

	def script_moveEndOfRow(self, gesture):
		self.sel_anchor = None
		if not self.grid:
			return
		self.col_idx = len(self.grid[self.row_idx]) - 1
		self.char_idx = len(self._current_item().full_label) - 1
		self._speak_current("char")

	def script_moveTopLeft(self, gesture):
		self.sel_anchor = None
		if not self.grid:
			return
		self.row_idx = 0
		self.col_idx = 0
		self.char_idx = 0
		ui.message("Začátek okna")
		self._speak_current("row")

	def script_moveBottomRight(self, gesture):
		self.sel_anchor = None
		if not self.grid:
			return
		self.row_idx = len(self.grid) - 1
		self.col_idx = len(self.grid[self.row_idx]) - 1
		self.char_idx = 0
		ui.message("Konec okna")
		self._speak_current("row")

	def _release_drag_lock(self):
		mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTUP, 0, 0)
		self.left_mouse_locked = False

	def _perform_click(self, button="left", double=False, exact=True):
		if self.left_mouse_locked:
			self._release_drag_lock()
		item = self._current_item()
		if not item:
			# Bez mapy není jasné, kam by se kliklo.
			ui.message("Načítám" if self._scan else "Prázdné okno")
			return
		x, y = item.get_char_coords(self.char_idx) if exact else item.get_click_coords(self.char_idx)
		winUser.setCursorPos(x, y)

		if button == "left":
			mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0)
			mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTUP, 0, 0)
			if double:
				mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0)
				mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTUP, 0, 0)
				ui.message("Dvojklik")
			else:
				ui.message("Levý klik")
		elif button == "right":
			mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_RIGHTDOWN, 0, 0)
			mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_RIGHTUP, 0, 0)
			ui.message("Pravý klik")
		elif button == "middle":
			mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_MIDDLEDOWN, 0, 0)
			mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_MIDDLEUP, 0, 0)
			ui.message("Prostřední klik")

		self._build_2d_map(preserve_pos=True, delay=350)

	def script_leftClickOrDoubleClick(self, gesture):
		if getLastScriptRepeatCount() == 1:
			self._perform_click(button="left", double=True)
		else:
			self._perform_click(button="left", double=False)

	def script_activateOrClickItem(self, gesture):
		self._perform_click(button="left", double=False, exact=False)

	def script_doubleClickItem(self, gesture):
		self._perform_click(button="left", double=True, exact=False)

	def script_invokeDefaultAction(self, gesture):
		item = self._current_item()
		if item:
			x, y = item.get_click_coords(self.char_idx)
			winUser.setCursorPos(x, y)
			try:
				obj = api.getDesktopObject().objectFromPoint(x, y)
				if obj:
					obj.doAction()
					ui.message(f"Aktivováno: {item.text}")
					self._build_2d_map(preserve_pos=True, delay=350)
					return
			except Exception:
				pass
		self._perform_click(button="left", double=False, exact=False)

	def script_rightClick(self, gesture):
		self._perform_click(button="right", double=False)

	def script_middleClick(self, gesture):
		self._perform_click(button="middle", double=False)

	def script_toggleDragLock(self, gesture):
		if not self.left_mouse_locked:
			self._move_mouse_to_current_pos(force=True)
			mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0)
			self.left_mouse_locked = True
			tones.beep(880, 60)
			ui.message("Levé tlačítko uzamčeno - táhněte šipkami")
		else:
			self._move_mouse_to_current_pos(force=True)
			self._release_drag_lock()
			tones.beep(440, 60)
			ui.message("Levé tlačítko uvolněno - puštěno")

	def _scroll_wheel(self, delta):
		self._move_mouse_to_current_pos(force=True)
		winUser.mouse_event(winUser.MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
		ui.message("Rolování nahoru" if delta > 0 else "Rolování dolů")
		self._build_2d_map(preserve_pos=True, delay=300)

	def script_scrollUp(self, gesture):
		self._scroll_wheel(120)

	def script_scrollDown(self, gesture):
		self._scroll_wheel(-120)

	def _nudge_pixel(self, dx, dy):
		x, y = winUser.getCursorPos()
		nx, ny = x + dx, y + dy
		winUser.setCursorPos(nx, ny)
		try:
			obj = api.getDesktopObject().objectFromPoint(nx, ny)
			name = (obj.name or obj.value or "") if obj else ""
			ui.message(f"X {nx}, Y {ny} {name}".strip())
		except Exception:
			ui.message(f"X {nx}, Y {ny}")

	def script_pixelLeft(self, gesture): self._nudge_pixel(-1, 0)
	def script_pixelRight(self, gesture): self._nudge_pixel(1, 0)
	def script_pixelUp(self, gesture): self._nudge_pixel(0, -1)
	def script_pixelDown(self, gesture): self._nudge_pixel(0, 1)
	def script_pixelLeftFast(self, gesture): self._nudge_pixel(-10, 0)
	def script_pixelRightFast(self, gesture): self._nudge_pixel(10, 0)
	def script_pixelUpFast(self, gesture): self._nudge_pixel(0, -10)
	def script_pixelDownFast(self, gesture): self._nudge_pixel(0, 10)

	def _search_in_grid(self, query, forward=True):
		if not self.grid or not query:
			return
		q = query.lower()
		flat = []
		curr_flat_idx = 0
		for r_idx, row in enumerate(self.grid):
			for c_idx, item in enumerate(row):
				if r_idx == self.row_idx and c_idx == self.col_idx:
					curr_flat_idx = len(flat)
				flat.append((r_idx, c_idx, item))

		total = len(flat)
		step = 1 if forward else -1
		for offset in range(1, total + 1):
			idx = (curr_flat_idx + offset * step) % total
			r_idx, c_idx, item = flat[idx]
			pos = item.full_label.lower().find(q)
			if pos != -1:
				self.row_idx = r_idx
				self.col_idx = c_idx
				self.char_idx = pos
				self._speak_current("item")
				return
		tones.beep(200, 80)
		ui.message(f"Text '{query}' nebyl nalezen")

	def script_findTextDlg(self, gesture):
		def _show_dlg():
			if self._suspended or not self.cursor_mode:
				return
			# Enter, šipky a Escape teď patří oknu hledání, ne MyCursoru.
			self._suspended = True
			self._deactivate_cursor_bindings()
			gui.mainFrame.prePopup()
			try:
				dlg = wx.TextEntryDialog(
					gui.mainFrame,
					"Zadejte hledaný text na obrazovce:",
					"Hledat v MyCursoru",
					self.last_search_query
				)
				confirmed = dlg.ShowModal() == wx.ID_OK
				val = dlg.GetValue().strip()
				dlg.Destroy()
			finally:
				gui.mainFrame.postPopup()
				self._suspended = False
				if self.cursor_mode:
					self._activate_cursor_bindings()
			if confirmed and val and self.cursor_mode:
				self.last_search_query = val
				wx.CallLater(200, self._search_in_grid, val, True)
		wx.CallAfter(_show_dlg)

	def script_findNext(self, gesture):
		if self.last_search_query:
			self._search_in_grid(self.last_search_query, forward=True)
		else:
			self.script_findTextDlg(gesture)

	def script_findPrev(self, gesture):
		if self.last_search_query:
			self._search_in_grid(self.last_search_query, forward=False)
		else:
			self.script_findTextDlg(gesture)

	def script_announcePosition(self, gesture):
		item = self._current_item()
		if not item:
			ui.message(f"Prázdné okno ({self.active_engine_name})")
			return
		x, y = item.get_char_coords(self.char_idx)
		ui.message(f"Řádek {self.row_idx + 1} z {len(self.grid)}, prvek {self.col_idx + 1}, X {x}, Y {y}, {self.active_engine_name}")

	def _ensure_selection_anchor(self):
		if self.sel_anchor is None:
			self.sel_anchor = (self.row_idx, self.col_idx, self.char_idx)

	def _get_selected_text(self):
		if not self.sel_anchor or not self.grid:
			return ""
		pos1 = self.sel_anchor
		pos2 = (self.row_idx, self.col_idx, self.char_idx)
		start, end = (pos1, pos2) if pos1 <= pos2 else (pos2, pos1)
		r1, c1, ch1 = start
		r2, c2, ch2 = end
		lines = []
		for r in range(r1, r2 + 1):
			row_items = self.grid[r]
			row_parts = []
			start_c = c1 if r == r1 else 0
			end_c = c2 if r == r2 else len(row_items) - 1
			for c in range(start_c, end_c + 1):
				txt = row_items[c].full_label
				s_ch = ch1 if (r == r1 and c == c1) else 0
				e_ch = (ch2 + 1) if (r == r2 and c == c2) else len(txt)
				row_parts.append(txt[s_ch:e_ch])
			lines.append(" ".join(row_parts))
		return "\r\n".join(lines)

	def script_selectNextChar(self, gesture):
		self._ensure_selection_anchor()
		if self._step_char(1):
			self._speak_current("char")
			ui.message("označeno")

	def script_selectPrevChar(self, gesture):
		self._ensure_selection_anchor()
		if self._step_char(-1):
			self._speak_current("char")
			ui.message("označeno")

	def script_selectNextWord(self, gesture):
		self._ensure_selection_anchor()
		if self._step_word(1):
			self._speak_current("word")
			ui.message("označeno")

	def script_selectPrevWord(self, gesture):
		self._ensure_selection_anchor()
		if self._step_word(-1):
			self._speak_current("word")
			ui.message("označeno")

	def script_selectNextRow(self, gesture):
		self._ensure_selection_anchor()
		if self._step_row(1):
			self._speak_current("row")
			ui.message("řádek označen")

	def script_selectPrevRow(self, gesture):
		self._ensure_selection_anchor()
		if self._step_row(-1):
			self._speak_current("row")
			ui.message("řádek označen")

	def script_markSelectionBlock(self, gesture):
		if self.sel_anchor is None:
			self.sel_anchor = (self.row_idx, self.col_idx, self.char_idx)
			ui.message("Začátek bloku uložen")
		else:
			text = self._get_selected_text()
			api.copyToClip(text)
			self.sel_anchor = None
			ui.message(f"Blok zkopírován do schránky: {len(text)} znaků")

	def script_copySelection(self, gesture):
		text = self._get_selected_text()
		if not text:
			item = self._current_item()
			text = item.text if item else ""
		if text:
			api.copyToClip(text)
			ui.message(f"Zkopírováno do schránky: {text}")
		else:
			ui.message("Nic není vybráno")

	def script_toggleRestriction(self, gesture):
		self.restriction = "screen" if self.restriction == "window" else "window"
		target_name = "obrazovku" if self.restriction == "screen" else "okno"
		ui.message(f"Omezení na {target_name}")
		self._build_2d_map(announce=True)
		self._watch_changes()

	def script_refreshMap(self, gesture):
		ui.message("Obnovuji mapu obrazovky")
		self._build_2d_map(preserve_pos=True, announce=True)

	def script_toggleOcrMode(self, gesture):
		if not HAS_UWP_OCR:
			ui.message("Modul Windows OCR není dostupný")
			return
		self.ocr_mode = not self.ocr_mode
		ui.message("Režim OCR" if self.ocr_mode else "Režim bez OCR")
		self._build_2d_map(preserve_pos=True, announce=True)

	def script_forceOcrScan(self, gesture):
		if not HAS_UWP_OCR:
			ui.message("Modul Windows OCR není dostupný")
			return
		self.ocr_mode = True
		ui.message("Spuštěno OCR")
		self._build_2d_map(preserve_pos=False, announce=True)
