"""The Mac menu bar (stress test of 0.0.47): Edit had no Undo or Redo, there was no Settings shortcut and no Reload, and
View offered "Show Tab Bar" and "Show All Tabs". No Mac here: a stand-in for the parts of AppKit and of pywebview 6's
menu builder the code touches. The real menu bar is checked by hand on a Mac."""
from __future__ import annotations

import functools
import sys
import types

import pytest

from meshpool_harness.ui import desktop as D

CMD, SHIFT, CTRL = 1 << 20, 1 << 17, 1 << 18


class Item:
    def __init__(self, title="", action=None, key=""):
        self.title, self.action, self.key, self.mask, self.sub, self.run = title, action, key, CMD, None, None

    @classmethod
    def alloc(cls):
        return cls()

    @classmethod
    def separatorItem(cls):
        return cls("-")

    def init(self):
        return self

    def initWithTitle_action_keyEquivalent_(self, title, action, key):
        self.__init__(title, action, key)
        return self

    def submenu(self):
        return self.sub

    def setSubmenu_(self, m):
        self.sub = m

    def setKeyEquivalent_(self, k):
        self.key = k

    def setKeyEquivalentModifierMask_(self, m):
        self.mask = m


class Menu:
    def __init__(self):
        self.items = []

    @classmethod
    def alloc(cls):
        return cls()

    def init(self):
        return self

    def numberOfItems(self):
        return len(self.items)

    def itemAtIndex_(self, i):
        return self.items[i]

    def removeItemAtIndex_(self, i):
        del self.items[i]

    def insertItem_atIndex_(self, item, i):
        assert 0 <= i <= len(self.items)                     # AppKit raises otherwise
        self.items.insert(i, item)

    def indexOfItemWithTarget_andAction_(self, target, action):
        return next((i for i, x in enumerate(self.items) if x.action == action), -1)


class MenuAction:
    def __init__(self, title, function):
        self.title, self.function = title, function


@pytest.fixture
def mac(monkeypatch):
    tabs = []

    class BrowserView:
        """pywebview 6.2.1, platforms/cocoa.py: the app, Edit and View menus it always makes, in another language."""
        def _recreate_menus(self, user):
            bar = Menu()
            for rows in ([("Über meshpool", "orderFrontStandardAboutPanel:", ""), ("-", None, ""), ("meshpool beenden", "terminate:", "q")],
                         [("Ausschneiden", "cut:", "x"), ("Kopieren", "copy:", "c"), ("Einsetzen", "paste:", "v")],
                         [("Vollbild", "toggleFullScreen:", "f")]):
                it = Item()
                it.sub = Menu()
                it.sub.items = [Item(*r) for r in rows]
                bar.items.append(it)
            return bar

        def _process_menu_items(self, items, parent):
            for a in items:
                it = Item(a.title, "handleMenuAction:")
                it.run = a.function
                parent.items.append(it)
    kit = types.SimpleNamespace(NSMenu=Menu, NSMenuItem=Item, NSWindow=types.SimpleNamespace(
        setAllowsAutomaticWindowTabbing_=tabs.append))
    mods = {"AppKit": kit, "webview": types.ModuleType("webview"), "webview.menu": types.SimpleNamespace(MenuAction=MenuAction),
            "webview.platforms": types.ModuleType("webview.platforms"),
            "webview.platforms.cocoa": types.SimpleNamespace(BrowserView=BrowserView)}
    for k, v in mods.items():
        monkeypatch.setitem(sys.modules, k, v)
    return types.SimpleNamespace(tabs=tabs, view=BrowserView)


def _rows(menu):
    return [(i.title, i.key, i.mask) if i.title != "-" else "-" for i in menu.items]


def test_undo_redo_settings_and_reload_are_in_the_mac_menus(mac):
    D._mac_default_menus()
    v = mac.view()
    for _ in range(2):                                        # pywebview builds the bar again when the window gets focus
        app, edit, view = (i.sub for i in v._recreate_menus(None).items)
        assert _rows(app) == [("Über meshpool", "", CMD), "-", ("Settings…", ",", CMD), "-", ("meshpool beenden", "q", CMD)]
        assert _rows(edit) == [("Undo", "z", CMD), ("Redo", "z", CMD | SHIFT), "-", ("Ausschneiden", "x", CMD),
                               ("Kopieren", "c", CMD), ("Einsetzen", "v", CMD)]
        assert _rows(view) == [("Reload", "r", CMD), "-", ("Vollbild", "f", CMD)]
        assert [i.action for i in edit.items[:2]] == ["undo:", "redo:"]          # to whatever has the cursor
    assert mac.tabs == [False]                                # no "Show Tab Bar", no "Show All Tabs"


def test_settings_and_reload_act_on_the_page(mac, monkeypatch):
    ran = []
    monkeypatch.setattr(D, "WINDOW", [types.SimpleNamespace(run_js=ran.append)])
    D._mac_default_menus()
    app, _, view = (i.sub for i in mac.view()._recreate_menus(None).items)
    app.items[2].run()
    view.items[0].run()
    assert ran == ["typeof openSettings === 'function' && openSettings()", D.MAC_RELOAD]
    monkeypatch.setattr(D, "WINDOW", [None])                  # no window (it is closing): nothing happens
    app.items[2].run()


def _refused(script, callback=None):
    raise AssertionError("evaluate_js runs the script through eval(), which the page's security policy refuses")


def test_no_menu_item_and_no_dropped_file_goes_through_eval(mac, monkeypatch):
    """On a real Mac window Settings, Reload and Report a problem did nothing: the page refuses eval(), and pywebview's
    evaluate_js is one. Its document events use the same call, so a dropped file came without its path."""
    ran, handlers = [], []

    class Win:
        evaluate_js = staticmethod(_refused)
        events = types.SimpleNamespace(loaded=[])

        @staticmethod
        def run_js(script):
            ran.append(script)
            return ["drop"] if script == "events" else None

        @property
        def dom(self):                                        # as pywebview: the events are read from the page, then set
            on = types.SimpleNamespace(**{k: handlers for k in self.evaluate_js("events")})
            return types.SimpleNamespace(document=types.SimpleNamespace(events=on))
    win = Win()
    Win.events.loaded = type("E", (list,), {"__iadd__": lambda me, f: me.append(f) or me})()
    monkeypatch.setattr(D, "WINDOW", [win])
    for what, call in (("settings", "openSettings()"), ("report", "reportProblem()"), ("reload", "location.reload()")):
        D._mac_action(what)
        assert call in ran[-1], what
    monkeypatch.setitem(sys.modules, "webview.dom", types.SimpleNamespace(DOMEventHandler=lambda f, *a: [f]))
    D._drop_paths(win)
    win.events.loaded[0]()
    assert len(handlers) == 1, "the page tells the app about a dropped file"
    handlers[0]({"dataTransfer": {"files": [{"name": "a.xlsx", "pywebviewFullPath": "/Users/me/a.xlsx"}]}})
    assert 'mhDropPaths(["/Users/me/a.xlsx"])' in ran[-1]


def test_a_pywebview_that_changed_inside_keeps_its_own_menus(mac, monkeypatch):
    monkeypatch.delattr(mac.view, "_process_menu_items")
    D._mac_default_menus()
    bar = mac.view()._recreate_menus(None)
    assert [len(i.sub.items) for i in bar.items] == [3, 3, 1]
    monkeypatch.setitem(sys.modules, "webview.platforms.cocoa", types.SimpleNamespace())
    D._mac_default_menus()                                    # nothing to wrap: no error


def test_the_window_asks_for_them_on_a_mac_only(monkeypatch):
    asked, menu = [], types.SimpleNamespace(Menu=lambda *a: a, MenuAction=lambda *a: a, MenuSeparator=object)
    fake = types.SimpleNamespace(settings={}, screens=[], menu=menu, start=lambda **k: None,
                                 create_window=lambda *a, **k: types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setitem(sys.modules, "webview.menu", menu)
    monkeypatch.setattr(D, "WINDOW", [None])
    monkeypatch.setattr(D, "_prefers_dark", lambda: False)
    monkeypatch.setattr(D, "_mac_default_menus", functools.partial(asked.append, "mac"))
    monkeypatch.setattr(sys, "platform", "darwin")
    assert D._native_window("http://127.0.0.1:1/") and asked == ["mac"]
    monkeypatch.setattr(sys, "platform", "win32")
    assert D._native_window("http://127.0.0.1:1/") and asked == ["mac"]


pytest.importorskip("playwright.sync_api")
from test_ui_bugs018 import app, page  # noqa: E402,F401  (the real app and a page on it)


def test_reload_keeps_a_typed_message_and_asks_about_unsaved_edits(page):  # noqa: F811
    page.evaluate("() => { window.before = 1; const i = document.querySelector('#input'); i.value = 'half a thought'; i.dispatchEvent(new Event('input')); EDX.dirty = true; }")
    page.evaluate(D.MAC_RELOAD)
    page.wait_for_selector(".dlg-scrim")
    assert page.evaluate("() => window.before") == 1
    page.keyboard.press("Escape")
    page.evaluate("() => { EDX.dirty = false; }")
    with page.expect_navigation():
        page.evaluate(D.MAC_RELOAD)
    page.wait_for_function("() => document.querySelector('#input')?.value === 'half a thought'")
    assert page.evaluate("() => window.before") is None
