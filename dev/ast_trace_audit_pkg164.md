# Modern_Agent AST Line-by-Line Audit (500-Line Segments)

- **Release:** `V10110-PKG164`
- **Executable Files Scanned:** `4`
- **Library/Engine Modules Scanned:** `144`
- **Critical / High Findings Across All 148 Files:** `0`

## 1. Executable Files (Every 500-Line Segment)

### `advanced_launcher.py` (834 lines, 8 findings)
- `L1-L500`: 5 finding(s)
  - `L79` **[LOW]** logger.warning() in except omits exc_info=True
  - `L189` **[LOW]** logger.warning() in except omits exc_info=True
  - `L207` **[LOW]** logger.warning() in except omits exc_info=True
  - `L255` **[LOW]** logger.warning() in except omits exc_info=True
  - `L326` **[LOW]** logger.warning() in except omits exc_info=True
- `L501-L834`: 3 finding(s)
  - `L505` **[INFO]** silent `except (ProcessLookupError, PermissionError): pass`
  - `L514` **[INFO]** silent `except (ProcessLookupError, PermissionError): pass`
  - `L669` **[LOW]** long function `main` (162 lines)

### `flask_wrapper.py` (507 lines, 1 findings)
- `L1-L500`: 1 finding(s)
  - `L131` **[LOW]** long function `create_app` (327 lines)
- `L501-L507`: clean

### `heartbeat_runner.py` (154 lines, 0 findings)
- `L1-L154`: clean

### `run_agent.py` (448 lines, 1 findings)
- `L1-L448`: 1 finding(s)
  - `L198` **[LOW]** long function `run_hud_conversation` (154 lines)

## 2. Non-Executable Modules with Findings (40/144 files)
- Severity totals: `{'MEDIUM': 27, 'LOW': 43, 'INFO': 17}`

### `agent_core/action/lib_bejson_modern_agent_domain_registry.py` (687 lines, 1 findings)
- `L501-L687`: 1 finding(s)
  - `L595` **[MEDIUM]** broad `except Exception: return ()` without logging

### `agent_core/action/lib_bejson_modern_agent_gatekeeper.py` (644 lines, 2 findings)
- `L1-L500`: 2 finding(s)
  - `L208` **[LOW]** long function `_assess_bash_fragment` (165 lines)
  - `L413` **[LOW]** long function `assess` (139 lines)

### `agent_core/action/lib_bejson_modern_agent_hook_runner.py` (976 lines, 4 findings)
- `L501-L976`: 4 finding(s)
  - `L736` **[LOW]** logger.warning() in except omits exc_info=True
  - `L741` **[LOW]** logger.warning() in except omits exc_info=True
  - `L753` **[LOW]** logger.warning() in except omits exc_info=True
  - `L882` **[LOW]** logger.warning() in except omits exc_info=True

### `agent_core/action/lib_bejson_modern_agent_seeded_hooks.py` (151 lines, 1 findings)
- `L1-L151`: 1 finding(s)
  - `L15` **[LOW]** long function `build_default_seeded_hooks` (137 lines)

### `agent_core/action/lib_bejson_modern_agent_tool_handlers.py` (756 lines, 4 findings)
- `L1-L500`: 4 finding(s)
  - `L9` **[LOW]** unused import `difflib`
  - `L10` **[LOW]** unused import `fnmatch`
  - `L13` **[LOW]** unused import `re`
  - `L49` **[LOW]** unused import `E_AGENT_UNKNOWN_TOOL`

### `agent_core/action/lib_bejson_modern_agent_workspace_backup.py` (330 lines, 2 findings)
- `L1-L330`: 2 finding(s)
  - `L117` **[INFO]** silent `except OSError: pass`
  - `L157` **[INFO]** silent `except OSError: pass`

### `agent_core/autonomous/lib_bejson_modern_agent_autonomous_fsm.py` (349 lines, 1 findings)
- `L1-L349`: 1 finding(s)
  - `L180` **[LOW]** long function `run` (170 lines)

### `agent_core/autonomous/lib_bejson_modern_agent_verifier_judge.py` (420 lines, 1 findings)
- `L1-L420`: 1 finding(s)
  - `L8` **[LOW]** unused import `ipaddress`

### `agent_core/autonomous/lib_bejson_modern_agent_vfs_checkpoints.py` (158 lines, 1 findings)
- `L1-L158`: 1 finding(s)
  - `L127` **[INFO]** silent `except OSError: pass`

### `agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_desktop_decstbm.py` (287 lines, 1 findings)
- `L1-L287`: 1 finding(s)
  - `L272` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_desktop_textual.py` (263 lines, 4 findings)
- `L1-L263`: 4 finding(s)
  - `L207` **[MEDIUM]** silent `except Exception: pass`
  - `L216` **[MEDIUM]** silent `except Exception: pass`
  - `L241` **[MEDIUM]** silent `except Exception: pass`
  - `L253` **[INFO]** silent `except asyncio.CancelledError: pass`

### `agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_mobile_tuipref.py` (424 lines, 3 findings)
- `L1-L424`: 3 finding(s)
  - `L299` **[MEDIUM]** silent `except Exception: pass`
  - `L406` **[MEDIUM]** silent `except Exception: pass`
  - `L418` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/engines/hud/slots/lib_bejson_modern_agent_engine_hud_slot_job_runner.py` (93 lines, 1 findings)
- `L1-L93`: 1 finding(s)
  - `L33` **[MEDIUM]** broad `except Exception: return None` without logging

### `agent_core/engines/hud/slots/lib_bejson_modern_agent_engine_hud_slot_sessions.py` (120 lines, 1 findings)
- `L1-L120`: 1 finding(s)
  - `L31` **[MEDIUM]** broad `except Exception: return ()` without logging

### `agent_core/engines/hud/wrappers/lib_bejson_modern_agent_engine_hud_wrap_orchestrator.py` (89 lines, 1 findings)
- `L1-L89`: 1 finding(s)
  - `L37` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/engines/hud/wrappers/lib_bejson_modern_agent_engine_hud_wrap_provider.py` (73 lines, 1 findings)
- `L1-L73`: 1 finding(s)
  - `L41` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/engines/hud/wrappers/lib_bejson_modern_agent_engine_hud_wrap_session.py` (104 lines, 1 findings)
- `L1-L104`: 1 finding(s)
  - `L41` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/engines/hud/wrappers/lib_bejson_modern_agent_engine_hud_wrap_tool.py` (101 lines, 1 findings)
- `L1-L101`: 1 finding(s)
  - `L39` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/engines/provider/lib_bejson_modern_agent_engine_provider_aicore_interactions.py` (144 lines, 1 findings)
- `L1-L144`: 1 finding(s)
  - `L72` **[LOW]** logger.warning() in except omits exc_info=True

### `agent_core/event_loop/lib_bejson_modern_agent_event_loop.py` (616 lines, 7 findings)
- `L1-L500`: 7 finding(s)
  - `L121` **[INFO]** silent `except RuntimeError: pass`
  - `L166` **[MEDIUM]** broad `except Exception: return False` without logging
  - `L172` **[INFO]** silent `except NotImplementedError: pass`
  - `L180` **[LOW]** logger.warning() in except omits exc_info=True
  - `L262` **[LOW]** logger.warning() in except omits exc_info=True
  - `L284` **[INFO]** silent `except AgentError: pass`
  - `L362` **[LOW]** long function `_execute_single_tool_call` (125 lines)

### `agent_core/hud/lib_bejson_modern_agent_hud_confirmation_bridge.py` (201 lines, 1 findings)
- `L1-L201`: 1 finding(s)
  - `L106` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/hud/lib_bejson_modern_agent_hud_controller.py` (450 lines, 4 findings)
- `L1-L450`: 4 finding(s)
  - `L166` **[INFO]** silent `except RuntimeError: pass`
  - `L174` **[INFO]** silent `except RuntimeError: pass`
  - `L244` **[LOW]** logger.warning() in except omits exc_info=True
  - `L262` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/hud/lib_bejson_modern_agent_hud_redactor.py` (75 lines, 1 findings)
- `L1-L75`: 1 finding(s)
  - `L43` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/hud/lib_bejson_modern_agent_hud_reducer.py` (292 lines, 1 findings)
- `L1-L292`: 1 finding(s)
  - `L69` **[LOW]** long function `reduce_hud_state` (224 lines)

### `agent_core/hud/lib_bejson_modern_agent_hud_terminal_guard.py` (148 lines, 5 findings)
- `L1-L148`: 5 finding(s)
  - `L79` **[INFO]** silent `except (ValueError, OSError): pass`
  - `L124` **[MEDIUM]** silent `except Exception: pass`
  - `L129` **[MEDIUM]** silent `except Exception: pass`
  - `L139` **[INFO]** silent `except (ValueError, OSError): pass`
  - `L146` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/hud/lib_bejson_modern_agent_slash_commands.py` (594 lines, 5 findings)
- `L1-L500`: 5 finding(s)
  - `L7` **[LOW]** unused import `asyncio`
  - `L8` **[LOW]** unused import `concurrent`
  - `L225` **[MEDIUM]** silent `except Exception: pass`
  - `L260` **[MEDIUM]** broad `except Exception: return None` without logging
  - `L269` **[MEDIUM]** broad `except Exception: return None` without logging

### `agent_core/hud/lib_bejson_modern_agent_slash_governance.py` (274 lines, 1 findings)
- `L1-L274`: 1 finding(s)
  - `L12` **[LOW]** unused import `Path`

### `agent_core/primitives/lib_bejson_modern_agent_atomic_writer.py` (62 lines, 1 findings)
- `L1-L62`: 1 finding(s)
  - `L12` **[LOW]** unused import `AgentError`

### `agent_core/process/lib_bejson_modern_agent_probe_channel.py` (106 lines, 1 findings)
- `L1-L106`: 1 finding(s)
  - `L70` **[INFO]** silent `except asyncio.TimeoutError: pass`

### `agent_core/process/lib_bejson_modern_agent_process_group.py` (220 lines, 4 findings)
- `L1-L220`: 4 finding(s)
  - `L97` **[INFO]** silent `except PermissionError: pass`
  - `L120` **[INFO]** silent `except ProcessLookupError: pass`
  - `L196` **[MEDIUM]** silent `except Exception: pass`
  - `L200` **[MEDIUM]** silent `except Exception: pass`

### `agent_core/provider/lib_bejson_modern_agent_context_bubble.py` (330 lines, 3 findings)
- `L1-L330`: 3 finding(s)
  - `L160` **[LOW]** logger.warning() in except omits exc_info=True
  - `L186` **[LOW]** logger.warning() in except omits exc_info=True
  - `L223` **[LOW]** logger.warning() in except omits exc_info=True

### `agent_core/provider/lib_bejson_modern_agent_credentials.py` (135 lines, 2 findings)
- `L1-L135`: 2 finding(s)
  - `L98` **[LOW]** logger.warning() in except omits exc_info=True
  - `L125` **[LOW]** logger.warning() in except omits exc_info=True

### `agent_core/provider/lib_bejson_modern_agent_free_models.py` (146 lines, 1 findings)
- `L1-L146`: 1 finding(s)
  - `L123` **[INFO]** silent `except OSError: pass`

### `agent_core/provider/lib_bejson_modern_agent_provider_transport.py` (335 lines, 4 findings)
- `L1-L335`: 4 finding(s)
  - `L295` **[MEDIUM]** silent `except Exception: pass`
  - `L311` **[LOW]** logger.warning() in except omits exc_info=True
  - `L322` **[LOW]** logger.warning() in except omits exc_info=True
  - `L331` **[INFO]** silent `except ValueError: pass`

### `agent_core/registry/lib_bejson_modern_agent_component_router.py` (200 lines, 1 findings)
- `L1-L200`: 1 finding(s)
  - `L128` **[LOW]** logger.warning() in except omits exc_info=True

### `agent_core/service/lib_bejson_modern_agent_engine_service.py` (441 lines, 4 findings)
- `L1-L441`: 4 finding(s)
  - `L109` **[LOW]** logger.warning() in except omits exc_info=True
  - `L150` **[LOW]** logger.warning() in except omits exc_info=True
  - `L250` **[INFO]** silent `except (queue.Empty, queue.Full): pass`
  - `L298` **[LOW]** logger.warning() in except omits exc_info=True

### `agent_core/service/lib_bejson_modern_agent_heartbeat.py` (695 lines, 5 findings)
- `L1-L500`: 5 finding(s)
  - `L159` **[LOW]** logger.warning() in except omits exc_info=True
  - `L221` **[LOW]** logger.error() in except omits exc_info=True
  - `L351` **[LOW]** logger.warning() in except omits exc_info=True
  - `L426` **[LOW]** logger.warning() in except omits exc_info=True
  - `L469` **[LOW]** long function `run_goal` (187 lines)

### `agent_core/session/lib_bejson_modern_agent_reconciliation.py` (205 lines, 1 findings)
- `L1-L205`: 1 finding(s)
  - `L194` **[LOW]** logger.error() in except omits exc_info=True

### `agent_core/session/lib_bejson_modern_agent_session_manager.py` (308 lines, 1 findings)
- `L1-L308`: 1 finding(s)
  - `L307` **[LOW]** logger.warning() in except omits exc_info=True

### `agent_core/spi/lib_bejson_modern_agent_interfaces.py` (605 lines, 2 findings)
- `L1-L500`: 2 finding(s)
  - `L8` **[LOW]** unused import `Awaitable`
  - `L8` **[LOW]** unused import `Callable`

