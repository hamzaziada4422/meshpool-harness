# Sourced by run_all.sh, update_flow.sh and dev_app.sh before they start anything: no program of the test kit may reach a
# paid model or any other outside service. The tester's accounts and own meshpool settings leave the environment, and
# every address except this computer goes to a proxy that is not there. A proxy of the tester's own must go too: some
# add a real key to calls by themselves, so a made-up key is no protection.
for v in $(env | cut -d= -f1 | grep -E '^(CLAUDE_|CLAUDECODE$|ANTHROPIC_|OPENAI_|CODEX_|AWS_|GH_|GITHUB_|GOOGLE_|AZURE_|GEMINI_|DEEPSEEK_|MESHPOOL_|MH_)'); do unset "$v"; done
for v in HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy; do export "$v=http://127.0.0.1:9"; done
export NO_PROXY=127.0.0.1,localhost,::1 no_proxy=127.0.0.1,localhost,::1
