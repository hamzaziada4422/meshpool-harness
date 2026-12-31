"""Live editing of the document open in Excel, Word or PowerPoint, from the meshpool panel (0.0.35).

Until 0.0.35 the panel sent the selection with the request and showed the answer as text; the user pressed Insert, and
the panel parsed the text into cells or a text box. Tables lost their formulas, nothing could be deleted or moved, and
the model never saw what its answer did to the file. Claude in Excel and PowerPoint, ChatGPT for Excel and the
open-source office-agents (MIT, github.com/hewliyang/office-agents) work another way, and this module follows them: the
model gets tools that act on the open document, the panel runs each one with Office.js and sends back what happened,
and the model reads, writes, checks and fixes the file itself, cell by cell and slide by slide.

How a call travels:

1. The model calls a tool below (set_cell_range, add_slide, edit_paragraphs...). run() emits
   {"type": "office_op", "id", "tool", "args", "host"} into the chat's events and waits.
2. The panel, which polls the chat's events, runs the tool in the document (office/tools.js), records the cells, slide
   or paragraphs it changed before and after (its change list, with Undo), and posts the result to
   POST /api/agent/<id>/office {"op": id, "ok", "result" | "error"}.
3. office_result() wakes the waiting call; the result goes back to the model as the tool result.

With no panel (a headless run, the chat opened in the app) a call fails after MH_OFFICE_OP_TIMEOUT_S with a plain
reason, and Stop ends the wait at once.
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path

from meshpool_harness.core import tools as T
from meshpool_harness.core.tools import ToolError

HOSTS = ("Excel", "Word", "PowerPoint")
_PANEL = re.compile(r"\[I am in (Excel|Word|PowerPoint), using the meshpool panel\.")
MAX_RESULT = 40000                       # characters of one result the model sees; the rest is cut with a note


def _o(props: dict, req: list) -> dict:
    return {"type": "object", "properties": props, "required": req, "additionalProperties": False}


S = {"type": "string"}
N = {"type": "number"}
I = {"type": "integer"}
B = {"type": "boolean"}
WHY = {"type": "string", "description": "A few words on why, shown to the user in the panel (max 60 characters)"}
SHEET = {"type": "integer", "description": "The worksheet's 1-based position, as get_workbook_info lists it"}
SLIDE = {"type": "integer", "description": "0-based slide index (the user's slide 1 is 0, slide 3 is 2)"}
SHAPE = {"type": "string", "description": "The shape's id from list_slide_shapes (stable; never guess a name)"}
PT = {"type": "number", "description": "Points (72 to an inch)"}
IMG = {"type": "string", "description": "The picture file's path, relative to the chat's folder or absolute"}

_STYLE = _o({
    "bold": B, "italic": B, "underline": B, "fontSize": N, "fontName": S,
    "fontColor": {"type": "string", "description": "Hex, e.g. '#1F4E79'"},
    "fill": {"type": "string", "description": "Background hex, e.g. '#DDEBF7'; 'none' clears it"},
    "numberFormat": {"type": "string", "description": "Excel number format, e.g. '#,##0.0' or '0.0%'"},
    "horizontalAlignment": {"type": "string", "enum": ["left", "center", "right"]},
    "wrapText": B,
    "border": {"type": "string", "enum": ["none", "thin", "medium", "thick", "top", "bottom", "outline"],
               "description": "A border around the cell, or only a top or bottom rule"},
}, [])
_CELL = _o({
    "value": {"description": "A number, text or boolean. Text that starts with = is written as text, not a formula"},
    "formula": {"type": "string", "description": "A formula starting with =, e.g. '=SUM(B2:B9)'"},
    "note": {"type": "string", "description": "A cell note (comment) to attach"},
    "style": _STYLE,
}, [])

# Excel ------------------------------------------------------------------------------------------------------------
EXCEL = {
    "get_workbook_info": T._fn(
        "get_workbook_info", "Excel. The workbook's sheets (1-based id, name, used range, visibility, tables, charts), "
        "the active sheet and the user's selection. Call it first in a chat: every other tool names a sheet by its id.",
        {}, []),
    "get_cell_ranges": T._fn(
        "get_cell_ranges", "Excel. Read cells: value, formula, number format and (includeStyles) font and fill. Returns "
        "a sparse map of A1 addresses. Read before you change a range so you keep what is there.",
        {"sheetId": SHEET, "ranges": {"type": "array", "items": S, "description": "A1 ranges, e.g. ['A1:F40', 'H2']"},
         "includeStyles": B, "cellLimit": {"type": "integer", "description": "Most cells to return (default 2000)"},
         "explanation": WHY}, ["sheetId", "ranges"]),
    "get_range_as_csv": T._fn(
        "get_range_as_csv", "Excel. A range's shown values as CSV, for reading a table quickly (no formulas or styles).",
        {"sheetId": SHEET, "range": S, "maxRows": {"type": "integer", "description": "Default 500"},
         "explanation": WHY}, ["sheetId", "range"]),
    "search_data": T._fn(
        "search_data", "Excel. Find cells whose value or formula contains a text (or matches a regex), across the "
        "workbook or one sheet or range. Returns addresses with their values, 100 at a time (use offset for more).",
        {"searchTerm": S, "sheetId": SHEET, "range": S, "matchCase": B, "regex": B, "inFormulas": B,
         "offset": I, "explanation": WHY}, ["searchTerm"]),
    "get_all_objects": T._fn(
        "get_all_objects", "Excel. List the charts, tables and pivot tables (with ids, sheets and ranges).",
        {"sheetId": SHEET, "explanation": WHY}, []),
    "screenshot_range": T._fn(
        "screenshot_range", "Excel. A picture of a range as Excel draws it (fonts, fills, borders, number formats, "
        "charts over it). Look after a batch of formatting or layout edits, or to see a chart, and fix what looks "
        "wrong. Up to 5,000 cells; take the part that matters.",
        {"sheetId": SHEET, "range": {"type": "string", "description": "A1 range, e.g. 'A1:H30'"}, "explanation": WHY},
        ["sheetId", "range"]),
    "insert_image": T._fn(
        "insert_image", "Excel. Put a picture file (PNG, JPEG, GIF, BMP, WebP or TIFF on this computer) on a sheet, "
        "its top-left corner at a cell. Without width and height it keeps its own size, at most 480 points wide.",
        {"path": IMG, "sheetId": SHEET, "cell": {"type": "string", "description": "Top-left cell, e.g. 'E2' (default A1)"},
         "width": PT, "height": PT, "name": S, "explanation": WHY}, ["path", "sheetId"]),
    "set_cell_range": T._fn(
        "set_cell_range", "Excel. WRITE values, formulas, notes and formatting into cells. range is the top-left cell "
        "or the full range; it grows to the size of cells (A1 with a 2x3 cells array is A1:C2). Returns the values "
        "Excel computed, so check them for #REF!, #NAME? and wrong numbers and fix them. OVERWRITE PROTECTION: it "
        "refuses to write over cells that already hold data and lists them; check they are cells the request means to "
        "change, not data to keep (then write elsewhere), and call again with allow_overwrite true. Do not ask the "
        "user: only deletes need their OK, and the panel asks for those itself. copyToRange fills the written pattern "
        "over a larger range with Excel's relative references (fill a formula down a column).",
        {"sheetId": SHEET, "range": S,
         "cells": {"type": "array", "items": {"type": "array", "items": _CELL},
                   "description": "Rows of cells; each cell has value or formula, and optional note and style"},
         "copyToRange": S, "allow_overwrite": B,
         "autofit": {"type": "boolean", "description": "Fit the written columns' width to their content"},
         "explanation": WHY}, ["sheetId", "range", "cells"]),
    "format_range": T._fn(
        "format_range", "Excel. Format a whole range at once (font, fill, number format, alignment, borders), leaving "
        "its values as they are.",
        {"sheetId": SHEET, "range": S, "style": _STYLE, "explanation": WHY}, ["sheetId", "range", "style"]),
    "clear_cell_range": T._fn(
        "clear_cell_range", "Excel. Clear a range: 'contents' (keeps formatting, default), 'formats' or 'all'.",
        {"sheetId": SHEET, "range": S, "clearType": {"type": "string", "enum": ["contents", "formats", "all"]},
         "explanation": WHY}, ["sheetId", "range"]),
    "copy_to": T._fn(
        "copy_to", "Excel. Copy a range to another place on the same or another sheet; formulas shift as in Excel's own "
        "copy and paste, and a larger destination repeats the source.",
        {"sheetId": SHEET, "sourceRange": S, "destinationRange": S,
         "destinationSheetId": {"type": "integer", "description": "Another sheet to paste into (default: the same)"},
         "explanation": WHY}, ["sheetId", "sourceRange", "destinationRange"]),
    "modify_sheet_structure": T._fn(
        "modify_sheet_structure", "Excel. Insert, delete, hide or unhide rows or columns, or freeze and unfreeze panes. "
        "reference is a row number ('5') or a column letter ('C'). Formulas that point at moved cells follow them.",
        {"sheetId": SHEET,
         "operation": {"type": "string", "enum": ["insert", "delete", "hide", "unhide", "freeze", "unfreeze"]},
         "dimension": {"type": "string", "enum": ["rows", "columns"]}, "reference": S,
         "count": {"type": "integer", "description": "How many rows or columns (default 1)"},
         "position": {"type": "string", "enum": ["before", "after"], "description": "insert: default before"},
         "explanation": WHY}, ["sheetId", "operation"]),
    "modify_workbook_structure": T._fn(
        "modify_workbook_structure", "Excel. Add, delete, rename, duplicate or move a worksheet, or set its tab colour. "
        "The result gives the new sheet's id.",
        {"operation": {"type": "string", "enum": ["create", "delete", "rename", "duplicate", "move", "tabColor"]},
         "sheetId": SHEET, "sheetName": {"type": "string", "description": "create: the new sheet's name"},
         "newName": {"type": "string", "description": "rename, or duplicate: the copy's name"},
         "position": {"type": "integer", "description": "create, duplicate, move: the 1-based position it goes to"},
         "tabColor": S, "explanation": WHY}, ["operation"]),
    "resize_range": T._fn(
        "resize_range", "Excel. Set column widths or row heights in points, or autofit them. range is 'A:D' for "
        "columns or '1:5' for rows.",
        {"sheetId": SHEET, "range": S, "width": N, "height": N, "autofit": B, "explanation": WHY},
        ["sheetId", "range"]),
    "modify_object": T._fn(
        "modify_object", "Excel. Create, update or delete a chart, table or pivot table. chart: properties chartType "
        "(e.g. ColumnClustered, Line, Pie, BarClustered, XYScatter), source range, anchor cell, title. table: "
        "properties range, hasHeaders, name, style. pivotTable: properties source, anchor, rows, columns, values "
        "(field names), name.",
        {"operation": {"type": "string", "enum": ["create", "update", "delete"]}, "sheetId": SHEET,
         "objectType": {"type": "string", "enum": ["chart", "table", "pivotTable"]},
         "id": {"type": "string", "description": "update, delete: the object's id or name from get_all_objects"},
         "properties": {"type": "object", "description": "See the description for each object type"},
         "explanation": WHY}, ["operation", "sheetId", "objectType"]),
}

# PowerPoint -------------------------------------------------------------------------------------------------------
POWERPOINT = {
    "get_presentation_info": T._fn(
        "get_presentation_info", "PowerPoint. The deck: every slide (index, id, layout, title and the first words of "
        "its text), the slide masters and their layouts (names and ids, for add_slide), and the selected slides. Call "
        "it first in a chat.", {}, []),
    "list_slide_shapes": T._fn(
        "list_slide_shapes", "PowerPoint. The shapes on one slide: id, name, type, position and size in points, and "
        "their text. Use the ids with read_slide_text, edit_slide_text and edit_slide_xml.",
        {"slide_index": SLIDE, "explanation": WHY}, ["slide_index"]),
    "read_slide_text": T._fn(
        "read_slide_text", "PowerPoint. The raw <a:p> paragraph XML of one shape's text, with its runs, bullets and "
        "formatting. Read it before edit_slide_text so the new text keeps the same look.",
        {"slide_index": SLIDE, "shape_id": SHAPE, "explanation": WHY}, ["slide_index", "shape_id"]),
    "read_slide_xml": T._fn(
        "read_slide_xml", "PowerPoint. The whole slide's OOXML (ppt/slides/slide1.xml of the slide exported on its "
        "own), for layout, tables, groups and anything list_slide_shapes does not show. Read it before edit_slide_xml.",
        {"slide_index": SLIDE, "explanation": WHY}, ["slide_index"]),
    "edit_slide_text": T._fn(
        "edit_slide_text", "PowerPoint. Replace one shape's paragraphs with new <a:p> XML (xmlns a is declared for "
        "you). The shape's <a:bodyPr> and <a:lstStyle> are kept. Escape & < > in text.",
        {"slide_index": SLIDE, "shape_id": SHAPE,
         "xml": {"type": "string", "description": "One or more <a:p>...</a:p> elements"},
         "explanation": WHY}, ["slide_index", "shape_id", "xml"]),
    "edit_slide_xml": T._fn(
        "edit_slide_xml", "PowerPoint. Edit a slide's OOXML as a diff: each edit replaces one exact piece of the XML "
        "read_slide_xml returned (find must occur exactly once) with new XML. Or give xml to replace the whole slide "
        "XML. The slide is re-inserted in its place with its layout; new external links are refused. Use it for "
        "positions, sizes, colours, tables, new shapes and anything the other tools do not cover.",
        {"slide_index": SLIDE,
         "edits": {"type": "array", "items": _o({"find": S, "replace": S}, ["find", "replace"]),
                   "description": "Exact find and replace pairs, applied in order"},
         "xml": {"type": "string", "description": "The whole new slide XML instead of edits"},
         "explanation": WHY}, ["slide_index"]),
    "add_slide": T._fn(
        "add_slide", "PowerPoint. Add a slide with a layout of the deck's own master (by layout name or id from "
        "get_presentation_info; default: a Title and Content layout), at a position (default: the end). title and "
        "body fill the layout's title and body placeholders; body lines become bullets.",
        {"layout": S, "position": {"type": "integer", "description": "0-based index the new slide gets"},
         "title": S, "body": {"type": "string", "description": "One bullet per line"}, "explanation": WHY}, []),
    "delete_slides": T._fn(
        "delete_slides", "PowerPoint. Delete one or more slides by 0-based index.",
        {"slide_indices": {"type": "array", "items": I}, "explanation": WHY}, ["slide_indices"]),
    "move_slide": T._fn(
        "move_slide", "PowerPoint. Move a slide to another 0-based position.",
        {"slide_index": SLIDE, "to_index": I, "explanation": WHY}, ["slide_index", "to_index"]),
    "duplicate_slide": T._fn(
        "duplicate_slide", "PowerPoint. Copy a slide; the copy goes right after it.",
        {"slide_index": SLIDE, "explanation": WHY}, ["slide_index"]),
    "screenshot_slide": T._fn(
        "screenshot_slide", "PowerPoint. A picture of a slide as PowerPoint draws it. Look after you add or lay out a "
        "slide, and fix overlaps, overflowing text and anything off the slide.",
        {"slide_index": SLIDE, "explanation": WHY}, ["slide_index"]),
    "read_slide_charts": T._fn(
        "read_slide_charts", "PowerPoint. The charts on one slide: shape id, position and size in points, chart type, "
        "title, categories, each series' name, values and colour, legend and data labels. Read it before "
        "edit_slide_chart.",
        {"slide_index": SLIDE, "explanation": WHY}, ["slide_index"]),
    "edit_slide_chart": T._fn(
        "edit_slide_chart", "PowerPoint. Add a native PowerPoint chart to a slide, change one, or delete one. create "
        "needs chart_type, categories and series; update changes only what you give (the rest is kept, its data "
        "included) and needs shape_id from read_slide_charts; delete needs shape_id. The chart's data is stored in the "
        "deck, so the user can open it with Edit Data. Position and size are in points; a new chart without them "
        "fills the middle of the slide.",
        {"slide_index": SLIDE,
         "operation": {"type": "string", "enum": ["create", "update", "delete"]},
         "shape_id": {"type": "string", "description": "update, delete: the chart's shape id from read_slide_charts"},
         "chart_type": {"type": "string", "enum": ["column", "bar", "line", "pie", "doughnut", "area"],
                        "description": "column: vertical bars; bar: horizontal bars"},
         "title": {"type": "string", "description": "The chart title; '' removes it"},
         "categories": {"type": "array", "items": S, "description": "The category labels (x axis, or pie slices)"},
         "series": {"type": "array", "items": _o({
             "name": S, "values": {"type": "array", "items": N, "description": "One per category"},
             "color": {"type": "string", "description": "Hex, e.g. '#1F4E79' (default: the theme's colours)"}},
             ["name", "values"]), "description": "One or more series; a pie or doughnut uses the first"},
         "stacked": {"type": "boolean", "description": "column, bar, area: stack the series"},
         "legend": {"type": "string", "enum": ["right", "bottom", "top", "left", "none"]},
         "data_labels": {"type": "boolean", "description": "Show each value on the chart"},
         "number_format": {"type": "string", "description": "Value format, e.g. '#,##0' or '0%'"},
         "left": PT, "top": PT, "width": PT, "height": PT, "explanation": WHY},
        ["slide_index", "operation"]),
    "insert_image": T._fn(
        "insert_image", "PowerPoint. Put a picture file (PNG, JPEG, GIF, BMP, WebP or TIFF on this computer) on a "
        "slide. Position and size are in points; without them it is fitted in the middle of the slide at its own "
        "shape. Give width or height alone to keep its shape.",
        {"path": IMG, "slide_index": SLIDE, "left": PT, "top": PT, "width": PT, "height": PT, "name": S,
         "explanation": WHY}, ["path", "slide_index"]),
    "read_slide_masters": T._fn(
        "read_slide_masters", "PowerPoint. The deck's slide masters and their layouts, with each one's shapes: id, "
        "name, type, placeholder type, position and size in points, text, fill and font. Read it before "
        "edit_slide_master.",
        {"master_id": {"type": "string", "description": "Only this master (default: every master)"},
         "explanation": WHY}, []),
    "edit_slide_master": T._fn(
        "edit_slide_master", "PowerPoint. Change a slide master, or one of its layouts, so every slide that uses it "
        "changes: add, update or delete its shapes (a logo text, footer, a colour band, the title placeholder's font, "
        "size and place). Use it for what the slides share, never slide by slide. Ids come from read_slide_masters.",
        {"master_id": {"type": "string", "description": "The master's id from read_slide_masters"},
         "layout_id": {"type": "string", "description": "Edit this layout of the master instead of the master"},
         "edits": {"type": "array", "items": _o({
             "action": {"type": "string", "enum": ["add", "update", "delete"]},
             "shape_id": {"type": "string", "description": "update, delete: the shape's id"},
             "shape_type": {"type": "string", "enum": ["textBox", "rectangle", "roundRectangle", "ellipse", "line"],
                            "description": "add: what to add (default textBox)"},
             "name": S, "text": S, "left": PT, "top": PT, "width": PT, "height": PT,
             "fill": {"type": "string", "description": "Hex fill, e.g. '#1F4E79'; 'none' clears it"},
             "line_color": {"type": "string", "description": "Hex outline colour; 'none' hides the outline"},
             "line_weight": PT,
             "font_color": {"type": "string", "description": "Hex, e.g. '#FFFFFF'"},
             "font_size": N, "font_name": S, "bold": B, "italic": B}, ["action"]),
             "description": "Applied in order"},
         "explanation": WHY}, ["master_id", "edits"]),
    "verify_slides": T._fn(
        "verify_slides", "PowerPoint. Check slides for shapes off the slide, shapes that overlap, empty placeholders "
        "and text likely too long for its box. Run it after a batch of edits and fix what it finds.",
        {"slide_indices": {"type": "array", "items": I, "description": "Default: every slide"}, "explanation": WHY},
        []),
    "redesign_deck": T._fn(
        "redesign_deck", "PowerPoint. Redesign the WHOLE open deck in a consulting (McKinsey-style) look: meshpool's "
        "deck engine rebuilds every slide with the same content in the same order (action titles, an icon on every "
        "item, real charts and diagrams, no plain bullet lists) and the new slides replace the old ones in this deck, "
        "with Undo. Use it for any request to restyle, uplift, redesign or make the whole deck look better or more "
        "professional. Never do that by hand with edit_slide_xml. Takes a few minutes. Do not ask first.",
        {"request": {"type": "string", "description": "What the user asked for, in their words, plus any style, "
                     "colour or audience they named"}, "explanation": WHY}, ["request"]),
}
DECK_OPS = {"export_deck", "replace_deck"}   # the panel's own steps for redesign_deck; the model never calls them

# Word -------------------------------------------------------------------------------------------------------------
WORD = {
    "get_document_structure": T._fn(
        "get_document_structure", "Word. The document's outline: paragraph count, every heading with its paragraph "
        "index, tables (with the paragraph they start at), sections, comments, whether tracked changes are on, and the "
        "paragraphs the user has selected. Call it first in a chat.", {}, []),
    "get_document_text": T._fn(
        "get_document_text", "Word. Paragraphs with their 0-based index and style, e.g. '[12] (Heading 2) Scope'. Use "
        "the indices with edit_paragraphs. Read 200 at a time on a long document.",
        {"start": I, "end": {"type": "integer", "description": "Inclusive (default start + 199)"}, "explanation": WHY},
        []),
    "get_paragraph_ooxml": T._fn(
        "get_paragraph_ooxml", "Word. The <w:p> XML of paragraphs, with their runs, styles and numbering, for exact "
        "formatting before an edit with ooxml.",
        {"paragraphIndex": I, "endParagraphIndex": I, "explanation": WHY}, ["paragraphIndex"]),
    "screenshot_document": T._fn(
        "screenshot_document", "Word. A picture of one page as Word lays it out (Word exports the document to PDF and "
        "the page is drawn from it). Look after formatting or layout edits: tables, headings, page breaks. Not in "
        "Word on the web.",
        {"page": {"type": "integer", "description": "1-based page number (default 1)"}, "explanation": WHY}, []),
    "edit_paragraphs": T._fn(
        "edit_paragraphs", "Word. Change paragraphs by their index from get_document_text: replace, insert_before, "
        "insert_after or delete. Give text (keeps the paragraph's own style), markdown (headings, lists, bold, tables) "
        "or ooxml. Edits run from the last index to the first, so give every index as it is now. With tracked "
        "changes on, Word records each edit as a revision.",
        {"edits": {"type": "array", "items": _o({
            "paragraph_index": I,
            "action": {"type": "string", "enum": ["replace", "insert_before", "insert_after", "delete"]},
            "text": S, "markdown": S, "ooxml": S,
            "style": {"type": "string", "description": "A built-in or document style name, e.g. 'Heading 2'"}},
            ["paragraph_index", "action"])},
         "explanation": WHY}, ["edits"]),
    "search_replace": T._fn(
        "search_replace", "Word. Find a phrase (up to 255 characters) and replace every match, or the first, keeping "
        "the run formatting around it. Returns how many were changed.",
        {"find": S, "replace": S, "matchCase": B, "wholeWord": B, "all": B, "explanation": WHY}, ["find", "replace"]),
    "set_track_changes": T._fn(
        "set_track_changes", "Word. Turn tracked changes on ('trackAll', 'trackMineOnly') or off ('off'). Turn it on "
        "before editing a contract or a document someone will review.",
        {"mode": {"type": "string", "enum": ["off", "trackAll", "trackMineOnly"]}, "explanation": WHY}, ["mode"]),
    "insert_image": T._fn(
        "insert_image", "Word. Put a picture file (PNG, JPEG, GIF, BMP, WebP or TIFF on this computer) in the "
        "document as its own paragraph, after a paragraph (by index from get_document_text; default: at the end). "
        "Without width it keeps its own size, at most the text width.",
        {"path": IMG, "paragraph_index": {"type": "integer", "description": "The picture goes after this paragraph"},
         "width": PT, "alt_text": {"type": "string", "description": "What the picture shows, for screen readers"},
         "explanation": WHY}, ["path"]),
    "add_comment": T._fn(
        "add_comment", "Word. Add a comment on a paragraph, or on the first match of a phrase in it.",
        {"paragraph_index": I, "find": S, "comment": S, "explanation": WHY}, ["paragraph_index", "comment"]),
}

EXEC = T._fn(
    "execute_office_js", "Run Office.js code in the open document when no other tool does the job (conditional "
    "formatting, data validation, sorting, filters, headers and footers...). The code is the body of an async "
    "function that gets `context` (Excel, Word or PowerPoint RequestContext, already inside the host's run). Load what "
    "you read, call `await context.sync()`, and return a JSON value. It cannot reach the network. Code that deletes, "
    "removes or clears anything is shown to the user to allow first; other code runs at once.",
    {"code": S, "explanation": WHY}, ["code"])

BY_HOST = {"Excel": EXCEL, "PowerPoint": POWERPOINT, "Word": WORD}
ALL = {n for d in BY_HOST.values() for n in d} | {"execute_office_js"}
READS = {"get_workbook_info", "get_cell_ranges", "get_range_as_csv", "search_data", "get_all_objects",
         "get_presentation_info", "list_slide_shapes", "read_slide_text", "read_slide_xml", "verify_slides",
         "read_slide_charts", "read_slide_masters",
         "get_document_structure", "get_document_text", "get_paragraph_ooxml",
         "screenshot_range", "screenshot_slide", "screenshot_document"}
SHOTS = {"screenshot_range": "Excel", "screenshot_slide": "PowerPoint", "screenshot_document": "Word"}
MAX_PDF = 12 * 1024 * 1024               # bytes of a Word document exported to PDF, for screenshot_document


def file_tool(name: str) -> bool:
    """A tool that builds, converts, recalculates or renders an Office file on disk (office_task, the office server's
    tools, which use LibreOffice), left out of a panel chat: there the work is done in the open document. The reader
    (read_document) stays, for a file the user attaches, and so do the one that reads a report's statements and the two
    that read a set of documents: what they find goes into the open workbook with set_cell_range."""
    n = name.replace("-", "_")
    if n == "office_task":
        return True
    return n.startswith("mcp__meshpool_office__") and not n.endswith(("__read_document", "__read_financials", "__document_grid", "__document_tables"))


def names(host: str) -> list[str]:
    """The tools for a host, reads first, in a fixed order (a stable prompt prefix)."""
    d = BY_HOST.get(host) or {}
    return list(d) + (["execute_office_js"] if d else [])


def schemas(host: str) -> list[dict]:
    d = BY_HOST.get(host) or {}
    return [d[n] for n in d] + ([EXEC] if d else [])


def host_of(text: str) -> str:
    """The Office app a panel chat runs in, from the panel's first message ("[I am in Excel, using the meshpool
    panel. ..."), or ""."""
    m = _PANEL.search(str(text or ""))
    return m.group(1) if m else ""


def is_tool(name: str) -> bool:
    return name in ALL


def timeout_s() -> float:
    try:
        return max(5.0, float(os.environ.get("MH_OFFICE_OP_TIMEOUT_S", "600")))
    except ValueError:
        return 600.0


def _action(name: str, a: dict) -> str:
    """What a structural or deleting step does, in plain words, for the panel's confirm card. "" for other steps."""
    def n(v):                                   # a 0-based index as the slide number people see
        return str(int(v) + 1) if str(v).lstrip("-").isdigit() else str(v)
    sheet = f" on sheet {a['sheetId']}" if a.get("sheetId") not in (None, "") else ""
    op = str(a.get("operation") or "")
    if name == "modify_sheet_structure" and op:
        dim = "columns" if a.get("dimension") == "columns" else "rows"
        ref = str(a.get("reference") or "").strip()
        try:
            cnt = max(1, int(a.get("count") or 1))
        except (TypeError, ValueError):
            cnt = 1
        if op == "unfreeze":
            return f"unfreeze panes{sheet}"
        if op == "freeze":
            return f"freeze {dim} up to {ref or cnt}{sheet}"
        span = ref if cnt <= 1 else f"{ref} to {int(ref) + cnt - 1}" if ref.isdigit() else f"{cnt} from {ref}"
        return f"{op} {dim} {span}{sheet}".replace("  ", " ")
    if name == "modify_workbook_structure" and op:
        what = a.get("sheetName") or (f"sheet {a['sheetId']}" if a.get("sheetId") else "a sheet")
        what = f"sheet {what}" if a.get("sheetName") else what
        return f"{op} {what}" + (f" to {a['newName']}" if op == "rename" and a.get("newName") else "")
    if name == "modify_object" and op:
        return f"{op} {a.get('objectType') or 'object'}{' ' + str(a['id']) if a.get('id') else ''}{sheet}"
    if name == "clear_cell_range":
        return f"clear {a.get('clearType') or 'contents'} of {a.get('range') or 'a range'}{sheet}"
    if name == "delete_slides":
        ix = a.get("slide_indices") if isinstance(a.get("slide_indices"), list) else []
        return f"delete slide{'s' if len(ix) != 1 else ''} {', '.join(n(i) for i in ix[:12])}".strip()
    if name == "move_slide":
        return f"move slide {n(a.get('slide_index'))} to {n(a.get('to_index'))}"
    if name == "edit_slide_chart" and op == "delete":
        return f"delete chart {a.get('shape_id') or ''} on slide {n(a.get('slide_index'))}".replace("  ", " ")
    if name == "edit_slide_master":
        ed = [e for e in (a.get("edits") if isinstance(a.get("edits"), list) else []) if isinstance(e, dict)]
        dels = sum(1 for e in ed if e.get("action") == "delete")
        what = f"layout {a['layout_id']}" if a.get("layout_id") else f"master {a.get('master_id') or ''}".strip()
        return f"edit {what}: {len(ed)} change{'s' if len(ed) != 1 else ''}" + (f", deleting {dels} shape{'s' if dels != 1 else ''}" if dels else "")
    if name == "execute_office_js":
        return "run Office.js code it wrote"
    if name == "redesign_deck":
        return "redesign the whole deck"
    if name == "replace_deck":
        return "put the redesigned slides in the deck"
    if name == "export_deck":
        return "read the whole deck"
    if name == "edit_paragraphs":
        ed = [e for e in (a.get("edits") if isinstance(a.get("edits"), list) else []) if isinstance(e, dict)]
        dels = sum(1 for e in ed if e.get("action") == "delete")
        return f"edit {len(ed)} paragraph{'s' if len(ed) != 1 else ''}" + (f", deleting {dels}" if dels else "")
    return ""


def summary(name: str, args: dict) -> str:
    """One line for the tool card and the panel's status line."""
    a = args if isinstance(args, dict) else {}
    why = str(a.get("explanation") or "").strip()
    act = _action(name, a)
    if act:                                     # deletes and structure: the card says exactly what, whatever the model says
        return (f"{act} ({why})" if why and why.lower() != act.lower() else act)[:120]
    if why:
        return why[:80]
    where = a.get("range") or a.get("sourceRange") or a.get("ranges") or ""
    if isinstance(where, list):
        where = ", ".join(str(x) for x in where[:3])
    if name == "screenshot_document":
        where = f"page {a.get('page') or 1}"
    if "slide_index" in a:
        where = f"slide {int(a['slide_index']) + 1 if str(a['slide_index']).lstrip('-').isdigit() else a['slide_index']}"
    if name == "insert_image":
        pic = os.path.basename(str(a.get("path") or "").replace("\\", "/")) or "a picture"
        where = f"{pic} on {where}" if "slide_index" in a else pic
    return f"{name.replace('_', ' ')}{(': ' + str(where)) if where else ''}"[:80]


def parse(name: str, raw, host: str) -> dict:
    """The model's arguments for one of the document tools, checked against its schema like core.tools.validate does
    for the classic tools (which keeps only its own schemas)."""
    if name not in names(host):
        raise ToolError(f"unknown tool '{name}' in {host}. The document tools here: {', '.join(names(host))}")
    if isinstance(raw, str) and raw.strip() in ("", "null"):
        raw = "{}"
    try:
        args = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except (json.JSONDecodeError, TypeError, ValueError) as e:
        raise ToolError(f"arguments for {name} are not valid JSON ({e}). Send a single JSON object.")
    if not isinstance(args, dict):
        raise ToolError(f"arguments for {name} must be a JSON object")
    why = T.bad_args_error(name, args)
    if why:
        raise ToolError(why)
    sch = next(s for s in schemas(host) if s["function"]["name"] == name)["function"]["parameters"]
    for k in sch.get("required", []):
        if k not in args:
            raise ToolError(f"{name}: missing required argument '{k}'")
    kinds = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
    for k in list(args):
        if k not in sch["properties"]:
            raise ToolError(f"{name}: unknown argument '{k}'; allowed: {', '.join(sch['properties'])}")
        t = sch["properties"][k].get("type")
        v = args[k] = T.coerce_arg(args[k], t) if isinstance(t, str) else args[k]
        if isinstance(t, str) and t in kinds and v is not None and \
                (not isinstance(v, kinds[t]) or (isinstance(v, bool) and t in ("integer", "number"))):
            raise ToolError(f"{name}: `{k}` must be {t}. Send the call again with a valid `{k}`.")
    return args


def _check(name: str, args: dict) -> dict:
    """Light checks with a fix the model can act on; the panel checks the rest against the document itself."""
    if not isinstance(args, dict):
        raise ToolError(f"{name}: the arguments must be an object.")
    if name == "set_cell_range":
        cells = args.get("cells")
        if not isinstance(cells, list) or not cells or not all(isinstance(r, list) and r for r in cells):
            raise ToolError("set_cell_range: cells must be a non-empty list of rows, each a non-empty list of cells, "
                            "e.g. [[{\"value\": \"Revenue\"}, {\"formula\": \"=SUM(B2:B9)\"}]].")
        if sum(len(r) for r in cells) > 20000:
            raise ToolError("set_cell_range: more than 20,000 cells in one call. Write the first rows, then use "
                            "copyToRange or more calls.")
    if name == "edit_slide_xml" and not (args.get("edits") or args.get("xml")):
        raise ToolError("edit_slide_xml: give edits (find and replace pairs) or xml (the whole slide).")
    if name == "edit_slide_chart":
        _check_chart(args)
    if name == "edit_slide_master":
        ed = args.get("edits")
        if not isinstance(ed, list) or not ed or len(ed) > 100:
            raise ToolError("edit_slide_master: give edits, a list of 1 to 100 {action, shape_id, ...}.")
        for i, e in enumerate(ed, 1):
            if not isinstance(e, dict) or e.get("action") not in ("add", "update", "delete"):
                raise ToolError(f"edit_slide_master: edit {i} needs action add, update or delete.")
            if e.get("action") in ("update", "delete") and not str(e.get("shape_id") or "").strip():
                raise ToolError(f"edit_slide_master: edit {i} ({e.get('action')}) needs shape_id from read_slide_masters.")
            for k in ("fill", "line_color", "font_color"):
                v = str(e.get(k) or "")
                if v and v.lower() != "none" and not re.fullmatch(r"#?[0-9A-Fa-f]{6}", v):
                    raise ToolError(f"edit_slide_master: edit {i}: {k} '{v}' is not a hex colour like '#1F4E79'.")
    if name == "insert_image" and not str(args.get("path") or "").strip():
        raise ToolError("insert_image: give path, the picture file on this computer.")
    if name == "edit_paragraphs" and not isinstance(args.get("edits"), list):
        raise ToolError("edit_paragraphs: give edits, a list of {paragraph_index, action, text|markdown|ooxml}.")
    if name == "execute_office_js" and not str(args.get("code") or "").strip():
        raise ToolError("execute_office_js: code is empty.")
    return args


def _check_chart(a: dict) -> None:
    op = a.get("operation")
    if op in ("update", "delete") and not str(a.get("shape_id") or "").strip():
        raise ToolError(f"edit_slide_chart: {op} needs shape_id, the chart's id from read_slide_charts.")
    if op == "create":
        miss = [k for k in ("chart_type", "categories", "series") if not a.get(k)]
        if miss:
            raise ToolError(f"edit_slide_chart: create needs {', '.join(miss)}.")
    cats, ser = a.get("categories"), a.get("series")
    if cats is not None and (not isinstance(cats, list) or len(cats) > 500):
        raise ToolError("edit_slide_chart: categories must be a list of up to 500 labels.")
    if ser is not None:
        if not isinstance(ser, list) or not ser or len(ser) > 50:
            raise ToolError("edit_slide_chart: series must be a list of 1 to 50 series.")
        for x in ser:
            vals = x.get("values") if isinstance(x, dict) else None
            if not isinstance(vals, list) or not all(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))
                                                     for v in vals):
                raise ToolError("edit_slide_chart: each series needs values, a list of numbers (null for a gap).")
            if isinstance(cats, list) and cats and len(vals) != len(cats):
                raise ToolError(f"edit_slide_chart: series '{x.get('name')}' has {len(vals)} values for "
                                f"{len(cats)} categories; give one value per category.")
            col = str(x.get("color") or "")
            if col and not re.fullmatch(r"#?[0-9A-Fa-f]{6}", col):
                raise ToolError(f"edit_slide_chart: color '{col}' is not a hex colour like '#1F4E79'.")


IMG_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "GIF": "image/gif", "BMP": "image/bmp"}
MAX_IMG_FILE = 40 * 1024 * 1024          # bytes of a picture file insert_image reads
MAX_IMG_SIDE = 2400                      # pixels: a larger picture is scaled down before it goes into the document


def image(agent, path: str) -> dict:
    """The picture file insert_image puts in the document, as the panel needs it: {b64, mime, w, h} (pixels). PNG and
    JPEG go as they are; other kinds are drawn again as PNG (or JPEG for a photo), and a very large one is scaled
    down. Raises ToolError with what to do."""
    raw = str(path or "").strip().strip('"')
    try:
        p = agent.ws._path(raw) if getattr(agent, "ws", None) else Path(raw).expanduser().resolve()
    except ToolError:
        raise
    except (OSError, ValueError) as e:
        raise ToolError(f"insert_image: cannot read {raw}: {e}")
    if not p.is_file():
        raise ToolError(f"insert_image: there is no file {raw}. Give the path of a picture on this computer.")
    if p.suffix.lower() in (".svg", ".svgz", ".emf", ".wmf", ".pdf", ".heic"):
        raise ToolError(f"insert_image: {p.suffix} pictures cannot go in this way. Convert it to PNG first.")
    if p.stat().st_size > MAX_IMG_FILE:
        raise ToolError(f"insert_image: {p.name} is over {MAX_IMG_FILE // 2**20} MB. Make a smaller copy first.")
    data = p.read_bytes()
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        raise ToolError(f"insert_image: {p.name} is not a picture meshpool can read (PNG, JPEG, GIF, BMP, WebP, "
                        "TIFF).")
    w, h, fmt = *im.size, im.format
    keep = fmt in ("PNG", "JPEG") and max(w, h) <= MAX_IMG_SIDE and not getattr(im, "is_animated", False)
    if keep:
        return {"b64": base64.b64encode(data).decode("ascii"), "mime": IMG_TYPES[fmt], "w": w, "h": h}
    if getattr(im, "is_animated", False):
        im.seek(0)
    alpha = im.mode in ("RGBA", "LA", "P") and (im.mode != "P" or "transparency" in im.info)
    im = im.convert("RGBA" if alpha else "RGB")
    if max(im.size) > MAX_IMG_SIDE:
        im.thumbnail((MAX_IMG_SIDE, MAX_IMG_SIDE))
    out = io.BytesIO()
    photo = not alpha and (fmt == "JPEG" or p.suffix.lower() in (".jpg", ".jpeg", ".webp", ".tif", ".tiff"))
    if photo:
        im.save(out, "JPEG", quality=88)
    else:
        im.save(out, "PNG", optimize=True)
    w, h = im.size
    return {"b64": base64.b64encode(out.getvalue()).decode("ascii"), "mime": "image/jpeg" if photo else "image/png",
            "w": w, "h": h}


def _shape(payload: dict) -> str:
    """The panel's answer as the tool result: its result as JSON (or text), cut to MAX_RESULT."""
    if not payload.get("ok"):
        err = str(payload.get("error") or "Office did not say why.").strip()
        raise ToolError(err[:4000])
    res = payload.get("result")
    out = res if isinstance(res, str) else json.dumps(res, ensure_ascii=False, default=str, separators=(",", ":"))
    if len(out) > MAX_RESULT:
        out = out[:MAX_RESULT] + (f"\n[cut: the result had {len(out):,} characters. Ask for a smaller range or fewer "
                                  "slides or paragraphs at a time.]")
    return out or "Done."


class Bridge:
    """The calls waiting for the panel, per agent (one chat). Thread-safe: the agent's tool thread waits in run(),
    the server's request thread answers in answer()."""

    def __init__(self):
        self.lock = threading.Lock()
        self.ops: dict[str, dict] = {}
        self.blobs: dict[str, dict] = {}      # op id -> the picture insert_image sends, fetched by the panel

    def blob(self, op_id: str) -> dict:
        with self.lock:
            b = self.blobs.get(str(op_id or ""))
        if not b:
            raise KeyError(op_id)
        return {"ok": True, "mime": b["mime"], "b64": b["b64"]}

    def open_ids(self) -> list[str]:
        with self.lock:
            return [k for k, p in self.ops.items() if not p["ev"].is_set()]

    def answer(self, op_id: str, payload: dict) -> None:
        with self.lock:
            p = self.ops.get(str(op_id or ""))
        if not p or p["ev"].is_set():
            raise ValueError("That document step is no longer waiting.")
        p["payload"] = payload if isinstance(payload, dict) else {"ok": False, "error": "Bad answer from the panel."}
        p["ev"].set()


def bridge(agent) -> Bridge:
    b = getattr(agent, "_office_bridge", None)
    if b is None:
        b = Bridge()
        agent._office_bridge = b
    return b


def run(agent, name: str, args: dict, host: str, stopped=lambda: False) -> str:
    """Send one tool call to the panel and wait for its answer. Raises ToolError with a plain reason on a failure,
    a panel that does not answer, or Stop (the caller turns Stop into its own Interrupted)."""
    args = _check(name, args)
    if name not in names(host):
        raise ToolError(f"{name} works in {', '.join(h for h in HOSTS if name in names(h))}, and this chat is in {host}.")
    if name == "redesign_deck":
        return redesign(agent, args, host, stopped)
    pic = image(agent, args["path"]) if name == "insert_image" else None
    if pic:                              # the picture itself waits here for the panel; the event only names it
        args = dict(args, image={"mime": pic["mime"], "w": pic["w"], "h": pic["h"]})
    payload = _ask(agent, name, args, host, stopped, pic)
    if name in SHOTS and payload.get("ok"):
        return _shape({"ok": True, "result": picture(agent, name, args, payload.get("result"))})
    return _shape(payload)


def _ask(agent, name: str, args: dict, host: str, stopped=lambda: False, blob: dict | None = None) -> dict:
    """One step in the panel: the event, the wait, the panel's raw answer ({ok, result} or {ok: False, error}).
    blob: a picture or file the panel fetches for this step (GET /api/agent/<id>/office/<op>)."""
    b = bridge(agent)
    op_id = "op-" + uuid.uuid4().hex[:12]
    p = {"ev": threading.Event(), "payload": None, "t": time.time()}
    with b.lock:
        b.ops[op_id] = p
        if blob:
            b.blobs[op_id] = blob
    agent.emit({"type": "office_op", "id": op_id, "tool": name, "host": host, "args": args,
                "summary": summary(name, args), "write": name not in READS and name != "export_deck"})
    limit = timeout_s()
    end = time.time() + limit
    try:
        while not p["ev"].wait(0.25):
            if stopped():
                break
            if time.time() > end:
                break
    finally:
        with b.lock:
            b.ops.pop(op_id, None)
            b.blobs.pop(op_id, None)
    if not p["ev"].is_set():
        agent.emit({"type": "office_op_done", "id": op_id, "ok": False})
        if stopped():
            raise ToolError("Stopped before the document step ran.")
        raise ToolError(f"The meshpool panel in {host} did not answer within {round(limit)} seconds, so nothing was "
                        "changed. It may be closed, or this chat was opened outside the panel. Tell the user to open "
                        "the meshpool panel in the document and ask again.")
    agent.emit({"type": "office_op_done", "id": op_id, "ok": bool(p["payload"].get("ok"))})
    return p["payload"]


MAX_DECK = 13 * 1024 * 1024              # bytes of a deck the panel sends for redesign_deck (one POST is 18 MB of base64)


def _free(root: Path, name: str) -> Path:
    """A path in root for name that no file has yet: "Deck.pptx", else "Deck (2).pptx"..."""
    stem, suf = Path(name).stem or "Deck", Path(name).suffix or ".pptx"
    p = root / f"{stem}{suf}"
    k = 2
    while p.exists():
        p, k = root / f"{stem} ({k}){suf}", k + 1
    return p


def redesign(agent, args: dict, host: str, stopped=lambda: False) -> str:
    """redesign_deck: the panel sends the open deck, the deck engine rebuilds every slide in a new look
    (engines/forge redesign_deck, through office_task), and the panel puts the new slides in place of the old ones,
    with Undo. Nothing in the deck changes until the new one is built."""
    if host != "PowerPoint":
        raise ToolError(f"redesign_deck works in PowerPoint, and this chat is in {host}.")
    request = str(args.get("request") or "").strip() or "Make the whole deck look like a consulting deck."
    got = _ask(agent, "export_deck", {"explanation": "read the deck to redesign it"}, host, stopped)
    if not got.get("ok"):
        raise ToolError(f"redesign_deck: PowerPoint did not send the deck ({str(got.get('error') or '')[:300]}). "
                        "Nothing was changed.")
    res = got.get("result") if isinstance(got.get("result"), dict) else {}
    try:
        raw = base64.b64decode(str(res.get("pptx") or ""), validate=False)
    except (ValueError, TypeError):
        raw = b""
    if not raw.startswith(b"PK"):
        raise ToolError("redesign_deck: PowerPoint sent no deck. Nothing was changed. Ask the user to save the deck "
                        "and try again.")
    if len(raw) > MAX_DECK:
        raise ToolError(f"redesign_deck: the deck is over {MAX_DECK // 2**20} MB (pictures, video), too large to send "
                        "to the deck engine. Nothing was changed.")
    root = Path(getattr(agent, "root", None) or tempfile.gettempdir())
    name = os.path.basename(str(res.get("name") or "").replace("\\", "/")) or "Deck.pptx"
    if not name.lower().endswith(".pptx"):
        name = Path(name).stem + ".pptx"
    src = _free(root, name)
    src.write_bytes(raw)
    t0 = time.time() - 1
    office = getattr(agent, "_office", None)
    if not callable(office):
        raise ToolError("redesign_deck: the deck engine is not available in this chat. Nothing was changed.")
    text, ok = office({"engine": "slides", "files": [src.name], "brief_ok": True,
                       "request": f"[revise deck: {src.name}] Redesign the whole deck. {request}"})
    if not ok:
        raise ToolError(f"redesign_deck: the deck engine did not finish, so the deck was not changed. {text[:1500]}")
    outs = sorted((f for f in root.glob("*.pptx") if f.stat().st_mtime >= t0 and not f.name.startswith("~$")),
                  key=lambda f: f.stat().st_mtime, reverse=True)
    if not outs:
        raise ToolError("redesign_deck: the deck engine made no deck, so nothing was changed. " + text[:800])
    new = outs[0].read_bytes()
    if len(new) > MAX_DECK:
        raise ToolError(f"redesign_deck: the new deck ({outs[0].name}) is over {MAX_DECK // 2**20} MB, too large to "
                        "put in the open deck. It is saved in the chat folder.")
    blob = {"b64": base64.b64encode(new).decode("ascii"), "mime": "application/vnd.openxmlformats-officedocument."
            "presentationml.presentation"}
    put = _ask(agent, "replace_deck", {"blob": {"name": outs[0].name, "bytes": len(new)},
                                       "explanation": "put the redesigned slides in"}, host, stopped, blob)
    if not put.get("ok"):
        raise ToolError(f"redesign_deck: the new deck is built ({outs[0].name} in the chat folder) but PowerPoint "
                        f"did not take its slides: {str(put.get('error') or '')[:400]}. The open deck is unchanged.")
    done = put.get("result") if isinstance(put.get("result"), dict) else {}
    return json.dumps({"redesigned": True, "slides": done.get("slides"), "copy": outs[0].name,
                       "next": "Look at two or three slides with screenshot_slide, fix what is wrong, then tell the "
                               "user in one or two lines what changed and that Undo in the panel puts the old deck "
                               "back."}, ensure_ascii=False)


def _pdf_page(b64: str, page: int) -> tuple[str, int]:
    """One page of the PDF Word exported for the panel (base64), drawn as a PNG: (base64 PNG, the page count)."""
    from meshpool_harness import pdfium_lock as PL
    try:
        raw = base64.b64decode(b64)
    except (ValueError, TypeError) as e:
        raise ToolError(f"screenshot_document: Word sent a PDF that is not valid base64 ({e}).")
    if len(raw) > MAX_PDF:
        raise ToolError("screenshot_document: the document is over 12 MB as a PDF. Read it with get_document_text.")
    if not raw.startswith(b"%PDF"):
        raise ToolError("screenshot_document: Word did not send a PDF. Read the document with get_document_text.")
    fd, path = tempfile.mkstemp(prefix="mp-word-", suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        count = PL.page_count(path)
        if page < 1 or page > count:
            raise ToolError(f"screenshot_document: there is no page {page}; the document has {count} page"
                            f"{'s' if count != 1 else ''}. Ask for page 1 to {count}.")
        img = PL.render_pages(path, [page - 1], width=1100)[0]
        buf = io.BytesIO()
        img.save(buf, "PNG", optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii"), count
    finally:
        with contextlib.suppress(Exception):
            PL.release(path)
        with contextlib.suppress(OSError):
            os.unlink(path)


def picture(agent, name: str, args: dict, res) -> dict:
    """A screenshot tool's answer. A tool result carries text only, so the picture is taken out of it and kept on the
    agent, which shows it to the model as an image right after the results (core._attach_images). The result says
    what the picture is, or that this model cannot see it."""
    res = dict(res) if isinstance(res, dict) else {}
    img, pdf = res.pop("image", None), res.pop("pdf", None)
    if pdf:
        try:
            page = max(1, int(args.get("page") or res.get("page") or 1))
        except (TypeError, ValueError):
            page = 1
        data, pages = _pdf_page(str(pdf), page)
        res.update(page=page, pages=pages)
        img = {"mime": "image/png", "data": data}
    if not isinstance(img, dict) or not img.get("data"):
        raise ToolError(f"{name}: Office returned no picture. Read the content with the other tools instead.")
    data = str(img["data"])
    if data.startswith("data:"):
        data = data.split(",", 1)[-1]
    if name == "screenshot_range":
        what = f"{res.get('range') or args.get('range')} on sheet {res.get('sheet') or args.get('sheetId')}"
    elif name == "screenshot_slide":
        what = f"slide {int(args.get('slide_index') or 0) + 1}"
    else:
        what = f"page {res.get('page')} of {res.get('pages')}"
    blind = getattr(agent, "_model_is_blind", None)
    if os.environ.get("MH_VISION", "1") == "0" or (callable(blind) and blind()):
        res["picture"] = (f"Taken ({what}), but this model cannot look at pictures, so it was not shown. Check the "
                          "content with the reading tools instead.")
        return res
    shots = getattr(agent, "_office_shots", None)
    if not isinstance(shots, list):
        shots = agent._office_shots = []
    shots.append((name, {"mime": str(img.get("mime") or "image/png"), "data": data, "label": f"{SHOTS[name]}, {what}:"}))
    res["picture"] = f"The picture of {what} follows as an image. Look at it and fix what is wrong."
    return res


GUIDE = {
    "Excel": (
        "You work in the user's open Excel workbook through the document tools. Each panel message carries "
        "<doc_context>: the sheets (id, used range, frozen panes), the active sheet and the selection as they are now; "
        "call get_workbook_info for tables and charts. Read "
        "before you write (get_cell_ranges, get_range_as_csv, search_data), and write with set_cell_range, "
        "format_range, copy_to, modify_sheet_structure, modify_workbook_structure and modify_object. Write formulas, "
        "never values you computed yourself, so the model stays live; inputs in blue font, formulas in black. After "
        "writing, read the values Excel returns and fix any error. After formatting or a chart, look at it with "
        "screenshot_range. Put a picture file on a sheet with insert_image. When the work needs facts you do not "
        "have (market sizes, prices, company figures, rates), research them with web_research and fetch_url, write "
        "the numbers into cells as inputs and put the source (site and date) in a cell next to them or in a Sources "
        "block. You can change this workbook: never tell the user you cannot edit it. Make the change in the "
        "workbook; do not answer with a table for the user to paste. Do not ask the user before a change: edit anything in the workbook; the "
        "panel asks the user itself before a delete, and every change has Undo. Do not build, convert, recalculate "
        "or render a copy of the file (no LibreOffice): Excel calculates. Say in one or two lines what you changed, "
        "with the cell addresses."),
    "Word": (
        "You work in the user's open Word document through the document tools: get_document_structure first, then "
        "get_document_text for the paragraphs you need, and change them with edit_paragraphs, search_replace and "
        "add_comment. Keep the document's own styles; after layout edits, look at the page with "
        "screenshot_document. Put a picture file in with insert_image. For a contract or anything under review, "
        "turn on tracked "
        "changes (set_track_changes) before editing. Research facts you need with web_research and fetch_url and "
        "cite the source. You can change this document: never tell the user you cannot. Make the change in the "
        "document; do not answer with text for "
        "the user to paste. Do not ask the user before a change; the panel asks them itself before a delete. Say in "
        "one or two lines what you changed."),
    "PowerPoint": (
        "You work in the user's open PowerPoint deck through the document tools: get_presentation_info first, then "
        "list_slide_shapes and read_slide_text or read_slide_xml before you edit. Add slides with add_slide using the "
        "deck's own layouts, edit text with edit_slide_text, and layout with edit_slide_xml (exact find and replace "
        "on the slide XML). Make charts with edit_slide_chart (native charts whose data the user can edit; "
        "read_slide_charts first to change one), never as a picture or drawn shapes, and put picture files on a slide "
        "with insert_image. To restyle the WHOLE deck (redesign, uplift, McKinsey or consulting style, better "
        "visuals and icons on every slide) call redesign_deck once: it rebuilds every slide with the deck engine and "
        "puts them in place; never do that slide by slide with edit_slide_xml. Research facts you need with "
        "web_research and fetch_url. Change what every slide shares (footer, logo text, colour band, title font) once, on the "
        "slide master or a layout, with read_slide_masters and edit_slide_master. Keep the deck's fonts, colours and template. Run verify_slides after a batch of edits and "
        "look at the slide with screenshot_slide, then fix what you find. Make the change in the deck; do not answer "
        "with text for the user to paste. Do not ask "
        "the user before a change; the panel asks them itself before a delete. Say in one or two lines what you "
        "changed, by slide number."),
}
