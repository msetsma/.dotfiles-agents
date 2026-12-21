# .dotfiles-agents task runner
.PHONY: help sync agent-sync agent-check agent-outdated agent-update githooks serve-restart

# On Windows a bare `bash` can resolve to the WSL launcher in System32, which runs
# the recipe inside a Linux distro. Make's own shell is Git's sh, where /usr/bin/bash
# is Git Bash.
BASH := bash
ifeq ($(OS),Windows_NT)
BASH := /usr/bin/bash
endif

help: ## list targets
	@printf "\nUsage: make <target>\n\nTargets:\n\n"
	@grep -E '^[a-z][a-z-]*:.*##' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*## "}{printf "  %-15s %s\n", $$1, $$2}'
	@printf "\n"

sync: agent-sync ## render + merge the catalog into every agent
agent-sync: ## render the catalog into every agent
	$(BASH) bin/agent-sync

agent-check: ## dry-run: show what would change
	$(BASH) bin/agent-sync --dry-run

agent-outdated: ## report newer npm / uv / git versions
	$(BASH) bin/agent-update

agent-update: ## apply updates, then re-sync
	$(BASH) bin/agent-update --apply

githooks: ## use githooks/ as the global git hooks dir (Python gate on every commit)
	git config --global core.hooksPath "$(CURDIR)/githooks"

serve-restart: ## restart every served MCP server (after a code update)
	@for p in $$HOME/Library/LaunchAgents/local.mcp.*.plist; do \
	  [ -e "$$p" ] || continue; l=$$(basename "$$p" .plist); \
	  echo "restart $$l"; launchctl kickstart -k "gui/$$(id -u)/$$l"; done
