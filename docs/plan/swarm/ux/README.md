# UX study, 23 December

Eight testers used the running app as different people; a second tester checked each report. 162 reported, 155 stand, in 14 items, one page each here.

Left out, or to know before starting:

- Rebuilding the message box as one row with all buttons inside (critic): the second tester found the two-row box normal. Only the edges and the second small line are in UXCOMPOSER.
- Removing cost information (critic): the running total was asked for on purpose (U-C3). It is moved to one quiet place, not removed.
- Removing the remembered folder for New completely (daily): it would break the folder chosen in setup. New follows the open chat instead (UXSIDEBAR).
- Leaving the conversation in place after Undo (approver): taking the reply out is by design, the window says so, and the question is put back in the box. Only the promises about files are fixed.
- Removing 'All files in the folder' everywhere (newcomer): it is useful in project folders. It goes only in chats with their own private folder.
- A scroll bar that is always visible on wide tables (consultant): the missing bar came from the test browser. Only the cell width is changed.
- A meshpool sign-in of its own for Gmail and Google Calendar: it needs a Google client that only the owner can register. UXCONNECT corrects the promise and the order.
- Changing the hand-off to the Hermes agent: the owner asked for it. Only the false warning goes.
- Closing file sharing between chats further or looser: the rule that refuses another chat's file is right. Only the missing header is fixed.
- Stopping a job with Esc only from the message box (daily): stopping from anywhere is intended by default. Esc now closes open things first and respects the setting.
- The 'ms-365-mcp-server: not found' cause itself (approver): it belongs to that test computer. Its place and wording are fixed.
- The model's own false or repeated sentences in the pictures: they were scripted by the test model. Only what the app keeps, repeats or fails to contradict is fixed.
- Arabic for Code mode tools (Git, terminal, pull requests): few people using Arabic meet them, and the text is large. All Chat mode screens are covered, each by the item that owns the function.
- A separate item for accessibility: it would touch the same functions as all others. Its defects are spread over the items that own those functions.
- Not left out, but to know before starting: app.js, core.py, agent_api.py, preview.js, composer.js, server.py and the CSS and strings files are shared, so ownership is by function, not by file. In three very long functions (applyEvRaw and renderSection in app.js, the POST handler in server.py) ownership is by case or branch, and in core.py _turn_inner, _chat_call_raw and _run_tool_raw only the named lines are to be changed. For applyEvRaw and renderSection each owner first moves their own cases or branches into separate functions.
- Not left out, but to know before merging: agreements between items are cur.failedTurn (set by UXFAIL, read by UXSTEPS and UXFILES), endSignIn() (UXCONNECT, called by UXKEYS), clearRetry() (UXFAIL, called by UXREPLY) and missing: true from the folder list (UXFAIL, shown by UXKEYS). testkit/ui_budget.json is updated once after the last merge, and an Arabic pass over the merged app comes last.
- Not checked by me: I read the code and confirmed that the pictures I looked up exist, but I did not run the app. Causes come from the testers' reports and my reading. The removal of the 'Working' line behind the 32 px jump and the reason the refreshed model list stays empty were not traced by anyone.
