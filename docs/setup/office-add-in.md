# meshpool in Excel, PowerPoint and Word

## Set it up in four steps

About a minute, and only once. You need the meshpool app open, and Microsoft 365, Office 2021 or later, or Office in a web browser.

In the meshpool app, open **Settings**, then **Connectors and tools**, then **Office apps**. Or click **Add** beside **Add to PowerPoint or Excel** on the start screen. The page shows one step at a time and ticks each one off as you go.

![The Office apps page in meshpool Settings](img/office-settings.png)

**1. Click Add to Office.** Your computer asks once if you trust meshpool. On Windows click **Yes**; on a Mac type your password and click **OK**.

![Step 1: click Add to Office](img/office-step-1.png)

**2. Close and reopen Excel, PowerPoint or Word.** Close the app completely (on a Mac, choose Quit from the app's menu), then open any file.

![Step 2: close and reopen Office](img/office-step-2.png)

**3. Click Add-ins, then meshpool.** Click **Add-ins** on the Home tab. meshpool is listed under **Developer Add-ins**: click it, and the panel opens next to your file.

![Step 3: click Add-ins, then meshpool under Developer Add-ins](img/office-step-3.png)

**4. Click Allow.** The first time, the panel shows six numbers and the meshpool app asks you to allow the same numbers. If they match, click **Allow**. That's it: ask the panel for what you need.

![Step 4: check the numbers and click Allow](img/office-step-4.png)

This is what the panel shows while it waits for you to click Allow:

<img src="img/office-panel-connect.png" alt="The meshpool panel in Excel, waiting to be allowed" width="360">

### Office in a web browser

On the Office apps page, click **Using Office in a web browser? Show those steps**.

1. Click **Add to Office** (as above). Then click **Show the certificate**, open `ca.crt` and choose to trust it.
2. Open any file at [office.com](https://www.office.com).
3. Click **Home**, then **Add-ins**, then **More add-ins**, then **Upload My Add-in**, and choose the meshpool file. **Copy file location** on the Office apps page copies where it is.
4. The meshpool panel opens (if not, click **Home**, then **Add-ins**, then **meshpool**). Then click **Allow** in the meshpool app.

![Office in a browser, step 3: upload meshpool once](img/office-web-step-3.png)

### I can't find meshpool in Add-ins

- Close Office completely and open it again.
- Windows: click **Home**, then **Add-ins**, then **More Add-ins**. Open the **My Add-ins** tab: meshpool is under **Developer Add-ins**. In some versions the button is **Insert**, then **My Add-ins**.
- Mac: click **Insert**, then the arrow next to **My Add-ins**: meshpool is under **Developer Add-ins**.
- The panel is blank: keep the meshpool app open while you use the panel.
- Office 2016 and 2019 are too old for the panel.

To remove it: Settings, Connectors and tools, Office apps, **Remove from Office**. Your files are not touched.

## What it does

The meshpool add-in opens a meshpool panel beside your file in Excel, PowerPoint and Word (Add-ins, then meshpool under Developer Add-ins). Ask for something and meshpool does it in the open file: it reads the sheet, slides or document, writes cells and formulas, adds and deletes sheets, rows and slides, and edits slide and paragraph XML. Each change is counted in a line above the message box; open it for the list, each with Undo.

Status: live editing is new in 0.0.35. It is tested end to end with stand-in Office objects and the real meshpool app, but it has not yet been checked in real Excel, PowerPoint and Word on Windows and Mac. Please report what you see.

## Which Office

Microsoft 365, Office 2021 or later on Windows and Mac, and Office on the web. Office 2016 and 2019 run add-ins in an older browser engine that cannot run the panel; the panel says so instead of staying empty.

Some steps need a recent Office. When yours is older, the step fails with a message that names what it needs, and meshpool uses another way or tells you:

- PowerPoint: editing a slide's XML, duplicating, moving with formatting kept and Undo of slide edits need PowerPointApi 1.8 (current Microsoft 365). Adding a slide needs PowerPointApi 1.4; a picture of a slide (screenshot_slide), charts (read_slide_charts, edit_slide_chart) and putting a picture file on a slide (insert_image) need PowerPointApi 1.8. Reading slide masters and layouts (read_slide_masters) needs PowerPointApi 1.3 and changing them (edit_slide_master) 1.4.
- Word: a picture of a page (screenshot_document) needs Word on Windows or Mac: Word on the web cannot export the document as PDF.
- Excel: a picture of a range (screenshot_range) needs ExcelApi 1.7; putting a picture file on a sheet (insert_image) needs ExcelApi 1.9. Copying a sheet needs ExcelApi 1.10. Notes use comments where Excel has no notes.
- Word: track changes and comments need WordApi 1.4.

## How it works

The panel is a web page that meshpool serves on this computer at `https://localhost:44317/office/taskpane.html`. Office loads it from there, so the panel only talks to the meshpool app running on your computer. meshpool then sends your request to the model you set up, the same as any other chat.

That HTTPS address serves only the panel and the few calls it makes (start a chat, send, read, stop, answer an approval or a question, and send back the result of a document step). The rest of the app is not reachable there, and the panel cannot pick a folder, an agent or a permission mode: its chats are plain Work chats with your usual settings.

## Connecting the panel

Anything on your computer can load the panel page, so the page carries no key. When you open the panel, it shows a six-digit code and asks the meshpool app to connect. The app shows the same code and asks you to allow it. Allow it only if the codes match. Until you do, the panel cannot start a chat, read your settings or answer an approval.

- The connection lasts until meshpool quits. Close and reopen the panel, or restart meshpool, and it asks again.
- The panel keeps its connection in memory, never on disk.
- If more than one request is waiting, the app shows each code. Allow only the one your panel shows, and deny the rest.
- Settings, Connectors and tools, Office apps shows how many panels are connected, with a button that disconnects them all. Removing the add-in disconnects them too.

Office loads add-in panels only over HTTPS, from a certificate the computer trusts. meshpool makes its own certificate for localhost. The certificate authority that signs it is limited to `localhost` and `127.0.0.1`, and its private key is thrown away as soon as the certificate is signed, so it cannot vouch for any other site.

## Set it up from a terminal, and details

From the app: Settings, Connectors and tools, Office apps, then Add to Office. Your system asks you to confirm the certificate (Windows shows a security warning, macOS asks for your password).

From a terminal:

```bash
meshpool office install
```

Then keep meshpool running, restart Excel, PowerPoint or Word, click **Add-ins**, and click meshpool under **Developer Add-ins**.

If you skipped trusting the certificate, run the install again (or click Trust the certificate in Settings): it asks again. The certificate lasts about two years; the install renews it when fewer than 30 days are left.

- Windows: meshpool registers the add-in under `HKEY_CURRENT_USER\Software\Microsoft\Office\16.0\WEF\Developer`, the same place Microsoft's developer tools use.
- Mac: meshpool copies the manifest into each app's `wef` folder under `~/Library/Containers`.
- Office on the web: Home, Add-ins, More add-ins, Upload My Add-in, then choose the manifest file the install printed. Your browser must trust the certificate too.

Other commands:

```bash
meshpool office status
```

```bash
meshpool office uninstall
```

`meshpool office install --apps excel,word` adds it to some apps only. `MH_OFFICE_PORT` changes the port (run the install again after changing it). `MH_OFFICE=0` turns the HTTPS listener off.

If you already used Microsoft's `npx office-addin-dev-certs install`, meshpool uses that certificate instead of making its own.

## How meshpool edits your file

meshpool edits your open Excel, PowerPoint or Word file itself; it needs no LibreOffice and makes no copy on disk to build, recalculate or render. It can change anything in the file and asks you only before it deletes something. The panel's chats always run on meshpool's own agent, whatever agent the app uses by default (only it has the document tools), and they stay in the panel: they are not listed in the meshpool app.

meshpool works the way Claude in Excel and ChatGPT for Excel do: the model calls document tools, and each call runs in the panel with Office's own JavaScript API, on the file you have open. Nothing is uploaded and no copy is made. The panel sends each step's result back to meshpool over its own endpoint (`POST /api/agent/<id>/office`), and meshpool reads it before the next step. So meshpool reads before it writes, checks what it wrote (errors in formulas, text that overflows a slide), and fixes it.

The tools, per app:

- Excel: read the workbook's sheets, cells (values, formulas, formats), a range as CSV, a search, and its tables, charts and pivot tables. Write cells and formulas (with notes and styles, and a fill-down copy), format, clear and copy ranges, insert and delete rows and columns, freeze panes, add, delete, rename, duplicate, move and color sheets, and add or change charts, tables and pivot tables. A write that would replace cells that already hold data is refused once with a list of those cells, so meshpool checks it is changing the right cells before it writes again. Formulas that reach outside the workbook, such as WEBSERVICE or HYPERLINK, are written as text.
- PowerPoint: list each slide's shapes, read slide text and slide XML, edit a shape's paragraphs (`<a:p>` XML, so bullets and formatting stay), edit a slide's XML by exact find and replace pairs (a diff, not a rewrite), add slides from the deck's own layouts, delete, move and duplicate slides, and check slides for text that overflows, shapes off the slide, empty placeholders and overlaps. A slide edit exports the slide, changes its XML with JSZip, checks that it still parses and adds no outside links, and puts it back in the same place.
- Word: read the document's structure (headings, paragraphs, tables), its text, and a paragraph's OOXML. Replace, insert or delete paragraphs (as text, Markdown or OOXML), find and replace, turn track changes on or off, and add comments.
- Every app: look at the result. screenshot_range (Excel), screenshot_slide (PowerPoint) and screenshot_document (Word) give meshpool a picture of a range, a slide or a page as Office draws it, and meshpool looks at it after a batch of formatting or layout edits and fixes what looks wrong. Excel draws the range (with its row numbers and column letters added by the panel); PowerPoint draws the slide; Word exports the document as PDF (up to 12 MB) and meshpool draws the page on your computer. The picture goes to the model only when the model takes images.
- PowerPoint: native charts. edit_slide_chart adds a column, bar, line, pie, doughnut or area chart (stacked where that applies) from categories and series, with title, colours, legend, data labels and number format; it changes a chart (only what is given, the rest of its data kept) or deletes one, and read_slide_charts reads a slide's charts back. The chart is PowerPoint's own: its data is in a workbook stored in the deck, so Edit Data works. It goes in with the slide edit above, so Undo puts the slide back. Charts PowerPoint made of other kinds (scatter, combo, 3-D) can be read, moved and resized, not rebuilt.
- PowerPoint: slide masters and layouts. read_slide_masters lists the deck's masters, their layouts and the shapes on each (id, name, kind, placeholder type, place and size, text, fill, line and font). edit_slide_master adds a text box, rectangle, rounded rectangle, oval or line to a master or one of its layouts, changes a shape's text, place, size, fill, line and font, or deletes it, so a footer, logo text, colour band or title font changes on every slide that uses it. The panel asks before deleting a master or layout shape. Undo deletes what was added and puts back the text, place, size, fill, line and font of what was changed; a deleted shape, and a gradient or picture fill that was replaced, come back only with PowerPoint's own Undo.
- Every app: put a picture file in the document. insert_image reads a PNG, JPEG, GIF, BMP, WebP or TIFF file on this computer (a path in the chat's folder or a full path), turns kinds Office does not take into PNG or JPEG and scales very large ones to 2,400 pixels; the panel then fetches the picture from meshpool by the step's id (`GET /api/agent/<id>/office/<op-id>`), so the picture never goes into the chat's saved history. PowerPoint places it on a slide (fitted and centred, or where asked), Excel at a cell, Word as its own paragraph after a given paragraph. SVG, EMF and PDF are refused with a note to convert to PNG first.
- Every app: run a short Office.js program for what the tools do not cover. The program cannot reach the network or the page, and the panel shows code that deletes, removes or clears anything before it runs, unless you chose Don't ask.

Planning mode offers only the reading tools.

## Asking before a change

The setting under the message box chooses when the panel asks you:

- Ask before deleting anything (default): deleting sheets, rows, columns, charts, slides, shapes or paragraphs, clearing cell contents, replacing text with nothing, rewriting a whole slide, and Office.js code that deletes, removes or clears. Everything else (writing cells and formulas, formatting, new sheets, slides, charts, text edits) is done at once, and stays in the change list with Undo.
- Ask before every change.
- Don't ask.

Don't allow stops that step and tells meshpool, which then asks you or takes another approach. The setting is kept on this computer.

## Changes and Undo

Every change meshpool makes is listed under "Changes in this document". Undo on a line puts that change back: the cells' formulas, number formats, fonts and fills as they were, a slide as it was, or the document body as it was. Undo all puts back every change, newest first. A deleted sheet cannot be restored by the panel; use Excel's own Undo. Office's own Undo (Ctrl+Z) still works for most steps.

## Files made in the meshpool app

When a chat in the meshpool app makes or changes an Excel, PowerPoint or Word file, its card under the reply carries that app's badge and an **Open in Excel** (PowerPoint, Word) button. The button opens the file in your own Office app: on a Mac it asks for Microsoft's app by name when it is installed, and elsewhere the app your system uses for that kind of file opens it. Only Office files (`.xlsx`, `.xlsm`, `.xls`, `.xlsb`, `.csv`, `.docx`, `.docm`, `.doc`, `.dotx`, `.rtf`, `.pptx`, `.pptm`, `.ppt`, `.ppsx`, `.pps`, `.potx`) of that chat open this way. A line under the cards says meshpool works in that app too. Once meshpool is added to Office, the line says to open the file and click meshpool on the Home tab; until then, it links to this Settings page.

## What the panel sends

Only when "Include the selection" is ticked, with your message:

- Excel: the selected cells, up to 4,000, with formulas and their values.
- Word: the selected text, or the whole document when nothing is selected (up to 60,000 characters).
- PowerPoint: the selected text, or the text of every slide when nothing is selected.

With every message, the panel also sends a short outline of the open file, so meshpool starts from the file as it is without a step to read it:

- Excel: the file name, each sheet's position, name, used range, frozen panes and whether it is hidden (up to 40 sheets), the active sheet and the selected range's address. No cell values.
- PowerPoint: the file name, the number of slides and the selected slides.
- Word: the file name, the number of paragraphs, whether tracked changes are on and the selected paragraphs.

The panel shows only what you typed. Beyond that, meshpool reads only what its tools ask for, and the panel shows each step as it runs.

## When meshpool does not edit

If meshpool answers without changing the file, or `MH_OFFICE_LIVE=0` turns live editing off, the answer comes with Insert buttons as before:

- Excel: Insert at selection, Insert in a new sheet, Undo insert.
- Word: Replace selection or Insert after, with headings, lists, bold and tables kept.
- PowerPoint: Insert on slide, or New slide.
- Copy, in every app.

When meshpool needs your approval or asks a question, the panel shows it, and you answer there.

## Settings

- `MH_OFFICE_LIVE=0`: no document tools; answers go back to Insert buttons.
- `MH_OFFICE_OP_TIMEOUT_S`: seconds meshpool waits for the panel to run one step (default 600). If the panel is closed, the step fails after that and nothing changes.

## Open source

The document tools follow the tool set of [office-agents](https://github.com/hewliyang/office-agents) (MIT), as do the screenshot tools, the outline sent with each message, slide charts and picture insert (office-agents edits a chart with code it runs on the slide package; meshpool takes a chart spec and writes the chart part, its embedded workbook and the frame itself). The panel ships [JSZip](https://stuk.github.io/jszip/) 3.10.1 (MIT) to edit slide XML.

## Tests

- `app/tests/test_office.py`: certificates, manifest, sideloading on Windows and Mac, the HTTPS listener, and the panel's parsing and rendering.
- `app/tests/test_office_media.py`: chart and picture calls, the picture file read, converted and held for the panel, the panel's fetch, and the chart XML, embedded workbook and package helpers for every chart type.
- `testkit/office_pptx_check.py`: the panel's chart and picture edits on a real deck built with python-pptx, read back with python-pptx and openpyxl and, with `--render`, drawn with LibreOffice.
- `app/tests/test_office_live.py`: the document tools, the wait for the panel, the result endpoint, and the panel's helpers (ranges, find and replace edits, formula guard).
- `testkit/office_panel.js`: the panel in Excel, Word and PowerPoint with stand-in Office objects, against the real app and the mock model, including meshpool editing a workbook live, Undo all, and a step you do not allow.
- `testkit/office_live.js`: live editing in all three apps against a stand-in Office that keeps real state (`testkit/office_fakes.js`: formulas that calculate, slides stored as XML and exported as real packages, Word paragraphs with styles, tracked changes and comments). The mock model works the way a model does in the panel: it reads first, fixes a `#DIV/0!` it caused, retries a write that overwrite protection refused, and fails a slide XML find before getting it right. The script checks the document after each flow (values, formats, row deletes and the references that follow them, sheets, charts, slide text and order, paragraph styles), the confirm cards for deletes, the change list, Undo on one change, Undo all back to the original document exactly, an older PowerPoint without slide editing, a picture of a range, a slide and a Word page that reaches the model as a PNG, and the outline sent with each message.
- `testkit/office_card.js`: the file cards of Office files in the app's chat (the badge, Open in Excel and Open in Word, the line about the Office apps), that the button hands that very file to the system, and that the route refuses other files and paths outside the chat.
- `testkit/office_settings.js`: Settings, Office apps, add and remove.
- `docs/setup/img/`: the walkthrough pictures above are screenshots of the Office apps page and the panel. The pictures inside each step are drawn by the page itself (a sketch of the Office ribbon, the system prompt and the Allow request), not screenshots of Microsoft Office.
