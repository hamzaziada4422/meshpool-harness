# How to answer a request

    DIR/desk/calls next                          the request that has waited longest: what is new in it
    DIR/desk/calls answer 12 --file reply.md     answer number 12 with words, or --text "..."
    DIR/desk/calls answer 12 --calls calls.json  answer it with tools
    DIR/desk/calls status                        what is waiting

- `next` comes back after 90 seconds if there is nothing (`--wait 300`: later). It then ends with 1. When everything is finished it ends with 3.
- `answer` waits for the next request too and prints it. With `--quiet` it doesn't.
- `calls.json` holds one `{"name": "...", "arguments": {...}}` or a list of them, or `{"text": "...", "calls": [...]}` for words
  and tools together. For a long value write it to a file and put `{"$file": "/path/script.py"}` in its place.
- Keep what you write for this in DIR/desk.

What to know:

- Read the system text and the list of tools once, all of them. The page gives their paths, and says later when they are the same.
- A page cuts long parts and names the file with the rest. Read the rest where it matters.
- Read what each tool brings back before you go on, and before you say that something is done. A step can fail.
- A call with a tool or a field that the request doesn't have isn't sent, and you are told what is wrong. Put it right.
- `chat` is the talk with the person. Everything else is a question on the side, without tools: answer in the form its system text
  asks for, mostly JSON with nothing around it. Where you are asked for a review, give your honest view of what it shows.
- Several requests can wait at once. Answer a review of slides before the others.
- While slides are being made, ask for the state of the job with the tool for it, then answer the questions on the side.
- When meshpool sends an answer back to you, see whether it is right. If it isn't, stay with yours and note the number.
- Don't look for a way around something meshpool doesn't allow.
