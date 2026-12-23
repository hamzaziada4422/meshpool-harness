"use strict";
/* meshpool icons: one set, one drawing for each meaning (V14). ICON.name is the drawing as text, 16 px unless the style
   says otherwise; it takes the colour of the words beside it. The set was approved with the work log system
   (docs/plan/look/boards/screens/system/icons.html); the second part is drawn in the same hand (18 grid, 1.6 line,
   square ends) for what only the app needs. The second value of a drawing with a direction turns it round in Arabic
   (.flip, shell.css). Loaded before every script that draws one. */
const I = (d, flip, dots) => `<svg${flip ? ' class="flip"' : ""} viewBox="0 0 18 18" width="16" height="16" fill="none" stroke="currentColor" stroke-width="${dots ? 2.6 : 1.6}" stroke-linecap="${dots ? "round" : "square"}" stroke-linejoin="miter" aria-hidden="true"><path d="${d}"/></svg>`;
const ICON = {
  home: I("M2.5 8 9 2.5 15.5 8M4 7v8.5h10V7M7.5 15.5v-5h3v5"),   // Home
  projects: I("M2.5 3h4v12.5h-4zM6.5 3h4v12.5h-4zM11.3 4.2l3-.8 2.2 11.3-3 .8z", 1),   // Projects
  folder: I("M2 14.5v-11h5l1.5 2H16v9z"),   // Folder on this computer
  artifacts: I("M5.5 2.5h7.5v10.5H5.5zM5.5 5H3v10.5h7.5V13M8 5.5h2.5M8 8h2.5"),   // Files, everything made here
  scheduled: I("M9 2.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM9 5.5V9l2.5 2"),   // Scheduled
  memory: I("M4.5 2.5h9v13L9 12l-4.5 3.5z"),   // Memory
  recap: I("M9 4.5C7.5 3.3 5 3 2.5 3.2v11C5 14 7.5 14.3 9 15.5c1.5-1.2 4-1.5 6.5-1.3v-11C13 3 10.5 3.3 9 4.5zM9 4.5v11"),   // Recap
  plugins: I("M6.5 2.5v3.5M11.5 2.5v3.5M4 6h10v2.5a5 5 0 0 1-10 0zM9 13.5v2.5"),   // Plugins
  bundles: I("M2.5 6 9 2.5 15.5 6v6.5L9 15.5l-6.5-3zM2.5 6 9 9l6.5-3M9 9v6.5"),   // Bundles of skills
  office: I("M2.5 3.5h13v11h-13zM10.5 3.5v11M12.5 6.5h1M12.5 9h1M5 6.5h3M5 9h3"),   // Office panel in Word, Excel and PowerPoint
  connect: I("M6.5 5.5H5a3.5 3.5 0 0 0 0 7h1.5M11.5 5.5H13a3.5 3.5 0 0 1 0 7h-1.5M6 9h6"),   // Connected apps
  settings: I("M2 5h7M13 5h3M2 13h3M9 13h7M11 3v4M7 11v4"),   // Settings
  month: I("M2.5 4h13v11.5h-13zM2.5 7.5h13M6 2.5V5M12 2.5V5"),   // Show the month
  code: I("M6 5 2 9l4 4M12 5l4 4-4 4"),   // Code
  menu: I("M2.5 4.5h13M2.5 9h13M2.5 13.5h13"),   // Pages and chats
  chat: I("M2.5 3.5h13v9H8l-3.5 3v-3h-2z"),   // Chat, an answer
  document: I("M4 2.5h7l3 3v10H4zM6.5 8h5M6.5 11h5"),   // Document
  workbook: I("M2.5 3.5h13v11h-13zM2.5 7.2h13M2.5 10.9h13M7 3.5v11"),   // Workbook
  slides: I("M2.5 3h13v8.5h-13zM9 11.5v2M5.5 15.5 9 13l3.5 2.5"),   // Slides
  pdf: I("M4 2.5h7l3 3v10H4zM11 2.5v3h3M4 9.5h10"),   // PDF
  webpage: I("M2.5 3.5h13v11h-13zM2.5 6.5h13M4.5 5h.01M6.5 5h.01"),   // Web page or tool
  picture: I("M2.5 3.5h13v11h-13zM2.5 12l4-4 3.5 3.5L12 9.5l3.5 3M12 6.5h.01"),   // Picture
  data: I("M3 4.5c0-2.7 12-2.7 12 0v9c0 2.7-12 2.7-12 0zM3 4.5c0 2.7 12 2.7 12 0M3 9c0 2.7 12 2.7 12 0"),   // Data file
  archive: I("M3 6h12v9.5H3zM2 2.5h14V6H2zM7.5 9h3"),   // Several files in one
  meeting: I("M2.5 4h13v11.5h-13zM6 2.5V5M12 2.5V5M6 10.5l2 2 4-4"),   // Calendar invitation
  email: I("M2 4h14v10.5H2zM2 5l7 5.5L16 5"),   // Email
  new: I("M9 3v12M3 9h12"),   // New
  search: I("M8 3a5 5 0 1 0 0 10A5 5 0 0 0 8 3zM12 12l4 4"),   // Search
  attach: I("M14 8.5 8.6 14a3.2 3.2 0 0 1-4.6-4.6L10 3.5a2.1 2.1 0 0 1 3 3L7.3 12.2a1 1 0 0 1-1.5-1.5L11 5.6"),   // Add a file
  send: I("M9 15V3M4 8l5-5 5 5"),   // Send
  stop: I("M5 5h8v8H5z"),   // Stop
  mark: I("M3 15l.7-3.5L12 3.2l2.8 2.8-8.3 8.3zM10.5 15.5h5"),   // Mark a change
  rename: I("M9 3v12M6.5 2.5H8l1 1 1-1h1.5M6.5 15.5H8l1-1 1 1h1.5M5.5 6h-3v6h3M12.5 6h3v6h-3"),   // Rename
  undo: I("M7 4 3 8l4 4M3 8h8a4 4 0 0 1 0 8H8", 1),   // Undo
  retry: I("M15 9a6 6 0 1 1-2-4.5M15.5 2v4h-4"),   // Try again
  copy: I("M6.5 6.5h9v9h-9zM11.5 6.5v-4h-9v9h4"),   // Copy
  save: I("M9 2.5v8M5.5 7.5 9 11l3.5-3.5M3 12v3.5h12V12"),   // Save a copy
  export: I("M9 11V2.5M5.5 6 9 2.5 12.5 6M3 10v5.5h12V10"),   // Export or share
  openin: I("M8 3.5H3v11.5h11.5V10M10.5 2.5h5v5M15.5 2.5 8.5 9.5", 1),   // Open in its own app
  full: I("M3 7V3h4M11 3h4v4M15 11v4h-4M7 15H3v-4"),   // Full view
  delete: I("M3 5h12M7 5V2.5h4V5M4.5 5l.7 10.5h7.6L13.5 5M7.5 8v4.5M10.5 8v4.5"),   // Delete
  move: I("M2 14.5v-11h5l1.5 2H16v9zM6 10h5M9 7.8l2.2 2.2L9 12.2", 1),   // Move to a project
  pin: I("M6 2.5h6M7 2.5v5L4.5 11h9L11 7.5v-5M9 11v5"),   // Pin
  filter: I("M2.5 4.5h13M5 9h8M7.5 13.5h3"),   // Filter
  sort: I("M5.5 3v12M2.5 12l3 3 3-3M12.5 15V3M9.5 6l3-3 3 3"),   // Sort
  grid: I("M3 3h4.5v4.5H3zM10.5 3H15v4.5h-4.5zM3 10.5h4.5V15H3zM10.5 10.5H15V15h-4.5z"),   // Show pictures
  list: I("M6.5 4.5H16M6.5 9H16M6.5 13.5H16M2.5 4.5h.8M2.5 9h.8M2.5 13.5h.8", 1),   // Show a list
  versions: I("M3.5 5.5A6.5 6.5 0 1 1 2.5 9M3 2v4h4M9 5.5V9l2.5 1.5"),   // Versions
  compare: I("M2.5 3h5v12h-5zM10.5 3h5v12h-5zM12 7h2M12 10h2"),   // Compare two versions
  translate: I("M2 4.5h8M6 2.5v2M8.5 4.5C8 8 5.5 10.5 2.5 11.5M4 7c1 2 3 3.5 5 4M9.5 15.5 12.5 8l3 7.5M10.5 13h4"),   // Make it in another language
  speak: I("M7 2.5h4v7H7zM4 8.5a5 5 0 0 0 10 0M9 13.5v2.5"),   // Speak
  plan: I("M2.5 4.5 4 6l2.5-3M2.5 12 4 13.5l2.5-3M9 5h7M9 12.5h7", 1),   // Plan first
  style: I("M2 14.5 6 3.5l4 11M3.5 11h5M11.5 14.5v-7M11.5 11a2.3 2.3 0 1 1 0 .5"),   // Writing style
  good: I("M2.5 8h3v7.5h-3zM5.5 8 9 2.5c1.5 0 2 1 1.7 2.5L10.2 7.5h5l-1.5 8H5.5"),   // Good answer
  poor: I("M2.5 10h3V2.5h-3zM5.5 10 9 15.5c1.5 0 2-1 1.7-2.5l-.5-2.5h5l-1.5-8H5.5"),   // Not good
  person: I("M9 2.5a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM3 15.5c.5-6 11.5-6 12 0z"),   // Person
  people: I("M6.5 3.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zM1.5 15c.4-5 9.6-5 10 0zM12 3.5a2.5 2.5 0 0 1 0 5M13.5 10.5c2 .5 3 2 3 4.5"),   // People
  asks: I("M9 2l6 2.5v4c0 4-2.5 6.3-6 7.5-3.5-1.2-6-3.5-6-7.5v-4z"),   // What it may do without asking
  private: I("M4 8h10v7.5H4zM6 8V5.5a3 3 0 0 1 6 0V8"),   // Private
  online: I("M9 2.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM2.5 9h13M9 2.5c-4 4-4 9 0 13M9 2.5c4 4 4 9 0 13"),   // On the internet
  running: I("M9 2.5a6.5 6.5 0 1 1-6.5 6.5M8 6.5 10.8 9 8 11.5"),   // Running
  waiting: I("M6 3v12M12 3v12"),   // Waiting for you
  failed: I("M9 2.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM9 5.5v4M9 12.3v.2"),   // Did not finish
  warning: I("M9 2.5 16.5 15.5h-15zM9 7v4M9 13v.2"),   // Take care
  info: I("M9 2.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM9 8.5v4M9 5.5v.2"),   // About this
  done: I("M3 9.5 7 13.5 15 4.5"),   // Done
  close: I("M4 4l10 10M14 4 4 14"),   // Close
  more: I("M3 9h.01M9 9h.01M15 9h.01", 0, 1), // More
  down: I("M4.5 7 9 11.5 13.5 7"),   // Opens a menu
  up: I("M4.5 11.5 9 7 13.5 11.5"),   // Up, the one before
  next: I("M7 4.5 11.5 9 7 13.5", 1),   // Next
  back: I("M11 4.5 6.5 9 11 13.5", 1),   // Back

  // what only the app needs, in the same hand
  file: I("M4 2.5h7l3 3v10H4zM11 2.5v3h3"),   // A file of any other kind
  video: I("M2.5 3.5h13v11h-13zM7.5 6.5v5l4-2.5z"),   // Video
  sound: I("M7 13V4l7.5-1.5v9M7 13a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM14.5 11.5a2 2 0 1 1-4 0 2 2 0 0 1 4 0z"),   // Sound
  look: I("M1.5 9C4.5 3.5 13.5 3.5 16.5 9 13.5 14.5 4.5 14.5 1.5 9zM9 7a2 2 0 1 0 0 4 2 2 0 0 0 0-4z"),   // Reading, looking
  tool: I("M11.5 2.5a4 4 0 0 0-3.6 5.7L2.5 13.5l2 2 5.3-5.4a4 4 0 0 0 5.3-5.3L12.8 7 11 5.2l2.3-2.3a4 4 0 0 0-1.8-.4z"),   // Another tool at work
  skill: I("M9 2.5 16 6 9 9.5 2 6zM2 9.5 9 13l7-3.5M2 13l7 3.5L16 13"),   // Skill
  agent: I("M4.5 4.5h9v9h-9zM7 2v2.5M11 2v2.5M7 13.5V16M11 13.5V16M2 7h2.5M2 11h2.5M13.5 7H16M13.5 11H16"),   // Agent, the model at work
  terminal: I("M3 4.5 7.5 9 3 13.5M9 14h6.5"),   // Terminal, a command
  branch: I("M4.5 2.5v13M4.5 11.5c5 0 9-1 9-4.5M13.5 3a2 2 0 1 0 0 4 2 2 0 0 0 0-4z"),   // Branch
  pullrequest: I("M4.5 6.5v5M4.5 2.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM4.5 11.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM13.5 11.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM13.5 11.5V4.5H9M11 2.5l-2 2 2 2"),   // Pull request
  favourite: I("M9 2.5l2 4.3 4.7.6-3.4 3.2.9 4.7L9 13l-4.2 2.3.9-4.7L2.3 7.4 7 6.8z"),   // Favourite
  checked: I("M9 2.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM6 9.2l2.2 2.2L12 7"),   // Checked, a finished step
  todo: I("M9 2.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13z"),   // A step not started
  computer: I("M2.5 3h13v9h-13zM9 12v3M5.5 15.5h7"),   // This computer
  light: I("M9 6a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM9 1.8v1.2M9 15v1.2M1.8 9H3M15 9h1.2M3.9 3.9l.9.9M13.2 13.2l.9.9M3.9 14.1l.9-.9M13.2 4.8l.9-.9"),   // Light
  dark: I("M15 10.8A6.3 6.3 0 0 1 7.2 3 6.3 6.3 0 1 0 15 10.8z"),   // Dark
  theme: I("M9 2.5a6.5 6.5 0 1 0 0 13zM9 2.5a6.5 6.5 0 0 1 0 13M11.5 5.5v7"),   // Appearance
  leave: I("M7.5 2.5h-5v13h5M7 9h9M12.5 5.5 16 9l-3.5 3.5", 1),   // Quit, sign out
  less: I("M3 9h12"),   // Less, zoom out
};
/* The names the older screens call. A new screen uses the names above. */
for (const [was, now] of Object.entries({trash: "delete", pencil: "mark", edit: "mark", plus: "new", chev: "down", chevR: "next", gear: "settings", clip: "attach",
  book: "artifacts", cube: "artifacts", brain: "memory", link: "connect", cloud: "online", globe: "online", fsheet: "workbook",
  fdoc: "document", fdeck: "slides", fimg: "picture", film: "video", audio: "sound", files: "file", diff: "compare",
  term: "terminal", run: "terminal", read: "look", eye: "look", side: "menu", star: "favourite", check: "done", check2: "checked",
  ring: "todo", x: "close", cpu: "agent", user: "person", refresh: "retry", pr: "pullrequest", plug: "plugins",
  stack: "projects", clock: "scheduled", codebr: "code", monitor: "computer", warn: "warning", lock: "private", folderopen: "folder",
  dir: "folder", ext: "folder", help: "info", logout: "leave", share: "export", dl: "save", bolt: "running", sun: "light", moon: "dark"})) ICON[was] = ICON[now];
