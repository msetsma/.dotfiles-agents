# .dotfiles-agents task runner
.PHONY: help sync agent-sync agent-check agent-outdated agent-update githooks serve-restart

help: ## list targets
	@printf "\nUsage: make <target>\n\nTargets:\n\n"
	@grep -E '^[a-z][a-z-]*:.*##' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*## "}{printf "  %-15s %s\n", $$1, $$2}'
	@printf "\n"

sync: agent-sync ## render + merge the catalog into every agent
agent-sync: ## render the catalog into every agent
	bash bin/agent-sync

agent-check: ## dry-run: show what would change
	bash bin/agent-sync --dry-run

agent-outdated: ## report newer npm / uv / git versions
	bash bin/agent-update

agent-update: ## apply updates, then re-sync
	bash bin/agent-update --apply

githooks: ## use githooks/ as the global git hooks dir (Python gate on every commit)
	git config --global core.hooksPath "$(CURDIR)/githooks"

serve-restart: ## restart every served MCP server (after a code update)
	@for p in $$HOME/Library/LaunchAgents/local.mcp.*.plist; do \
	  [ -e "$$p" ] || continue; l=$$(basename "$$p" .plist); \
	  echo "restart $$l"; launchctl kickstart -k "gui/$$(id -u)/$$l"; done
