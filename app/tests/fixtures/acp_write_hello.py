"""Used by test_acp_server_e2e.py: the scripted model's command writes hello.txt in the working folder."""
with open("hello.txt", "w", encoding="utf-8", newline="\n") as f:
    f.write("hi from acp\n")
