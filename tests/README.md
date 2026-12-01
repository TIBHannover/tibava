# Writing a readable test

Run the suite with `uv run --package backend --group dev pytest`. This page is about how a test reads: a
developer new to the code should see from the test alone what it protects and why.

- **One behaviour per test.** If a test checks a second, separate thing ("…and a shorter overlap does not
  cut"), split it. Cases of the same rule go into one parametrized test, each with an `id`
  (`pytest.param(..., id="negative_border")`), so a failure names the case.
- **Name the behaviour, say why in a one-line docstring.** The name says what happens
  (`test_the_decoy_rule_keeps_the_path_off_the_cone`). The docstring adds what the name can't: the reason or
  the scenario ("Why the rule exists: the path search rewards every detection, …"). Leave it out when the name
  already says everything.
- **Describe the module and its scenario at the top.** For algorithm tests, the module docstring explains the
  synthetic input (`tests/plugins/ball_clips.py`, `swapped_state` in `test_crossing_relink.py`), so the
  assertions read as "the output lies on the known truth".
- **Show why a rule exists with a control test.** Next to "the rule fixes X", a test that X happens without the
  rule (`test_without_the_decoy_rule_the_path_sits_on_the_cone`). It also proves the scenario is hard enough:
  a test whose input never needed the rule can't fail.
- **Check that the test can fail.** Break the code under test on purpose (switch the rule off, reverse a sign)
  and watch the test go red before you rely on it.
- **Use the shared builders.** `tests/factories.py` (`make_user`, `make_video`, `make_run`, `run_payload`,
  `run_plugin_now`) and the fixtures in `tests/conftest.py` (`alice` logged in on `client`, `register_plugin`,
  `enqueued_tasks`, `published_events`, …) instead of a local copy.
