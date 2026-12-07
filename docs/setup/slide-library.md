# Slide library

meshpool comes with a slide library. It holds slide layouts, icons and chart styles. When you ask for a deck, meshpool uses the library to draw some slides from a real layout, in your deck's colours and fonts. You can add your own templates, and a company can share one library with everyone.

## Ask for slides the library can serve

The library helps most when you name the structure and say how many items it has.

- "A 5-step process for onboarding." meshpool draws it from a process layout with five steps.
- "A 3-level pyramid of our priorities."
- "A cycle with four stages."
- Other structures it knows: funnel, timeline, matrix, Venn diagram, agenda.
- For charts, give the real numbers or attach the file. A library chart style sets the colours and the gap. The values are always yours.
- For icons, name one icon set for the whole deck, so the icons match.

If no layout has the right number of items, meshpool draws the slide as you wrote it.

## Add your own templates

1. Open Settings, then Slide library.
2. Choose a folder, or drop a `.zip`. It can hold `.pptx`, `.potx`, `.svg`, `.png`, `.emf` and `.json` files.
3. Wait for the import to finish. Files you added before are skipped.

From the terminal: `meshpool library add PATH`. Use `meshpool library status` to see the counts and `meshpool library remove` to delete your own library. The built-in library cannot be removed.

Your library lives in the meshpool data folder, in `slide-library`.

## What is never copied out

The library is for layouts and styles only.

- Sample text, numbers and names in a library slide are never put on your slides. Only your own words and numbers are used.
- Licensed templates and icons stay on this computer. They are not copied into your decks as files.
- The built-in library is never included when you export your own.

## Share one library across a company

One person builds the library, and everyone else reads it.

1. On the computer that has the library, run `meshpool library export slide-library.zip`. You get one archive with a list of every file and its checksum. Only your own library goes in.
2. Put the archive where your team can reach it. A shared folder works, and so does a web address that starts with `https://`.
3. On each computer, set `MH_SHARED_LIBRARY`:
   - To a folder: set it to the unpacked library folder.
   - To a web address: set it to the address of the archive, and set `MH_SHARED_LIBRARY_SHA256` to its checksum. Or put the checksum in a file named like the archive with `.sha256` added, such as `slide-library.zip.sha256`.
4. For a web address, run `meshpool library sync`. meshpool downloads the archive, checks it, and keeps it in the data folder under `shared-library`. A download that does not match its checksum is refused and not used.

A shared library is read after your own library and before the built-in one. If two libraries hold the same slide, yours wins. Nobody can change the shared library from meshpool: it is opened read only.

To move your own library to a new computer, run `meshpool library export` on the old one and `meshpool library import PATH` on the new one. The import needs a computer that has no library yet.
