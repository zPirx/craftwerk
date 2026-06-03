from dev_center.core.hooks import HookEvent, HookResult
from dev_center.core.tool_registry import registry
import logging

def install_builtin_hooks(hook_registry, ui_callback, review_callback=None):

    # Priority 10: Screen Bash Commands
    def bash_screener(tool_name, args, context, **_):
        if tool_name == "execute_bash":
            command = args.get("command", "")
            from dev_center.core.command_screener import screen
            verdict = screen(command)

            if verdict.verdict == "deny":
                logging.warning(f"Command denied by screener: {command}")
                return HookResult.deny(f"Command blocked by security policy ({verdict.reason}). Pattern: {verdict.pattern}")

            if verdict.verdict == "ask":
                context["_force_confirmation"] = True
                context["_confirmation_reason"] = verdict.reason

        return HookResult.passthrough()

    # Priority 20: Ask User for Confirmation
    def confirmation_gate(tool_name, args, context, **_):
        tool = registry.get_tool(tool_name)
        if not tool:
            return HookResult.passthrough()

        needs_confirm = getattr(tool, "requires_confirmation", False) or context.get("_force_confirmation")

        if not needs_confirm:
            return HookResult.passthrough()

        # Build Message
        reason = context.get("_confirmation_reason")
        if reason:
            msg = f"Security Warning: {reason}\n\nCommand:\n{args.get('command')}"
        else:
            try: msg = tool.confirmation_message(args)
            except Exception: msg = f"Allow agent to run '{tool_name}'?"

        logging.info(f"Prompting user for confirmation: {tool_name}")
        approved = ui_callback(msg)

        if not approved:
            logging.info(f"User declined operation: {tool_name}")
            return HookResult.deny("User declined the operation.")

        logging.info(f"User approved operation: {tool_name}")
        return HookResult.passthrough()

    hook_registry.register(HookEvent.PRE_TOOL_USE, bash_screener, priority=10)

    # Priority 15: Dry Run Review Gate
    def review_gate(tool_name, args, context, **_):
        if tool_name not in {"write_file", "apply_patch", "replace_text", "replace_regex"}:
            return HookResult.passthrough()

        if context.get("options", {}).get("agent_mode") != "review":
            return HookResult.passthrough()

        context["dry_run"] = True
        try:
            tool = registry.get_tool(tool_name)
            parsed_args = tool.args_schema(**args) if tool.args_schema else None
            result = tool.execute(parsed_args, context)
        except Exception as e:
            return HookResult.deny(f"Dry run failed: {e}")
        finally:
            context["dry_run"] = False

        if result.is_error:
            return HookResult.deny(f"Dry run failed: {result.content}")

        if not result.details or len(result.details) != 2:
            return HookResult.deny("Dry run did not return valid diff details.")

        orig, prop = result.details

        import threading
        event = threading.Event()
        result_data = {}

        def resolve_cb(approved, reason=""):
            result_data["approved"] = approved
            result_data["reason"] = reason
            event.set()

        if review_callback:
            review_callback(args.get("path", "unknown"), orig, prop, tool_name, resolve_cb)
        else:
            return HookResult.passthrough()

        from dev_center.ui_qt.shared import global_logs
        global_logs.append("System Log", f"[DEBUG] Thread pausing for user review of {tool_name}...")
        event.wait(timeout=3600)
        global_logs.append("System Log", f"[DEBUG] Thread unpaused! Approved: {result_data.get('approved')}")

        if not result_data.get("approved"):
            return HookResult.deny(f"User rejected the change. Reason: {result_data.get('reason', 'None provided')}")

        return HookResult.passthrough()

    hook_registry.register(HookEvent.PRE_TOOL_USE, review_gate, priority=15)
    hook_registry.register(HookEvent.PRE_TOOL_USE, confirmation_gate, priority=20)
