# 上游 v3.8.26 回归对比

- 日期：2026-12-12
- 上游 checkout：`ref/upstream-v3.8.26`（tag v3.8.26）
- 合并版：`versions/v3.8.26/merged`
- 测试模块：63 个，每个模块单独子进程，超时 300 秒
- 总耗时：纯上游约 60s，合并版约 59s

## 运行命令

```bash
"$PY" -X utf8 tools/run_upstream_tests.py \
  --results docs/verification/upstream-full-results.json

# 先跑重点类（Task 11 Step 2）：
"$PY" -X utf8 tools/run_upstream_tests.py --only \
  TestAutoCombatTask TestBaseCombatTask TestCombatCheck TestCD TestCon \
  TestChar TestCloudCombatTarget TestOneTimeCombatRestart
```

每条测试的结果由自定义 TestResult 以测试 id 为键写成 JSON，没有解析文本输出；
超时的模块记为 `timeout`。

## 结果

| 遍 | 通过 | 失败(fail) | 错误(error) | 跳过 | 超时 |
|---|---|---|---|---|---|
| 纯上游 (a) | 594 | 3 | 28 | 0 | 0 |
| 合并版 (b) | 594 | 3 | 28 | 0 | 0 |

- (a) 失败集合：31 条
- (b) 失败集合：31 条
- **只在 (b) 失败：0 条**（判定要求为 0）
- 只在 (b) 通过：0 条

## 两边都失败的测试

以下测试在纯上游和合并版下都失败，属于测试环境限制，不是本次合并引入的差异。

### 测试环境：任务对象由 object.__new__/裸 stub 构造，没有 _app（14 条）

- `TestAbyssRestart.TestAbyssRestart.test_failed_navigation_does_not_force_combat`
- `TestCombatCheck.TestCombatCheck.test_enter_combat_loads_chars_before_target_check`
- `TestDeathReentry.TestFarmEchoDeathReentry.test_failed_recovery_after_walking_to_boss_stops`
- `TestDeathReentry.TestFarmEchoDeathReentry.test_heal_point_set_only_after_recovery`
- `TestDeathReentry.TestFarmEchoDeathReentry.test_revive_without_teleport_still_stops_task`
- `TestDeathReentry.TestFarmEchoDeathReentry.test_stop_after_max_recovery_retries`
- `TestDeathReentry.TestFarmEchoDeathReentry.test_teleport_again_and_do_not_count_death_round`
- `test_autopick_abyss.AutoPickAbyssTest.test_disappearance_checks_stay_near_last_marker`
- `test_autopick_abyss.AutoPickAbyssTest.test_force_only_after_both_disappear`
- `test_autopick_abyss.AutoPickAbyssTest.test_frame_reset_preserves_pending_start`
- `test_autopick_abyss.AutoPickAbyssTest.test_last_joint_sighting_refreshes_time`
- `test_autopick_abyss.AutoPickAbyssTest.test_marker_may_linger_up_to_half_second`
- `test_autopick_abyss.AutoPickAbyssTest.test_other_combat_task_can_consume_shared_sighting`
- `test_autopick_abyss.AutoPickAbyssTest.test_run_checks_disappearance_and_clears_on_leaving_team`

### 测试环境：self._app 为 None，tr() 无法调用（14 条）

- `TestChar.TestChar.test_luhesi_cd`
- `TestChar.TestChar.test_suoming_portrait`
- `TestChar.TestChar.test_switch_cd`
- `TestCon.TestCon.test_con_full`
- `TestCon.TestCon.test_con_full2`
- `TestCon.TestCon.test_con_full3`
- `TestCon.TestCon.test_con_full4`
- `TestCon.TestCon.test_con_full5`
- `TestCon.TestCon.test_con_full6`
- `TestForte.TestForte.test_forte1`
- `TestForte.TestForte.test_forte3`
- `TestForte.TestForte.test_forte4`
- `TestKey.TestKey.test_key1`
- `TestMap.TestTacet.test_find_path`

### 测试环境：没有真实游戏画面/OCR，in_combat() 返回 None（3 条）

- `TestChar.TestChar.test_aemeath_lib`
- `TestCombatCheck.TestCombatCheck.test_4k_combat_check`
- `TestCombatCheck.TestCombatCheck.test_in_combat_check`

## 结论

- (b) 的失败集合与 (a) 完全相同，满足「(b) 失败集合 ⊆ (a) 失败集合」。
- 没有超时、没有跳过。
- 重点类 `TestAutoCombatTask`、`TestBaseCombatTask`、`TestCombatCheck`、`TestCD`、`TestCon`、
  `TestChar`、`TestCloudCombatTarget`、`TestOneTimeCombatRestart` 在单独跑时也是两遍一致。
- 合并版没有让任何上游测试新增失败。
