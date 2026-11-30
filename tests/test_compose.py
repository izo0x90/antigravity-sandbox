import unittest

from agy_sandbox import compose
from agy_sandbox.compose import SandboxPlan, plan
from agy_sandbox.config import AgyConfig, HostBrowserConfig, SshConfig, SshServerConfig
from agy_sandbox.errors import ConfigError
from agy_sandbox.workload import WorkloadRef

WORKLOAD = WorkloadRef(dir="/state/kits/x/workload", fingerprint="sha256:abc")


def make_plan(**overrides) -> SandboxPlan:
    cfg = AgyConfig(project_name="demo", agent="claude", kits=["claude", "chrome-devtools"])
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return plan(cfg, workspace="/w", workload=WORKLOAD)


class TestPlan(unittest.TestCase):
    def test_sandbox_local_attaches_agent_and_mixins_only(self):
        p = make_plan()
        self.assertEqual(p.mixin_names(), ["claude", "chrome-devtools"])
        self.assertEqual(p.kit_args, ())
        self.assertEqual(p.auth_mode, "sandbox-local")
        self.assertEqual(p.workspace, "/w")

    def test_proxy_managed_adds_credentials_kits_after_their_agent(self):
        p = make_plan(auth_mode="proxy-managed", kits=["claude", "codex", "chrome-devtools"])
        self.assertEqual(p.mixin_names(), ["claude", "claude-credentials", "codex", "codex-credentials", "chrome-devtools"])
        self.assertTrue(all(m.bundled for m in p.mixins))

    def test_proxy_managed_refuses_two_agents_that_share_a_credential_service(self):
        with self.assertRaises(ConfigError) as ctx:
            make_plan(auth_mode="proxy-managed", kits=["claude", "opencode"])
        self.assertIn("'anthropic'", ctx.exception.message)
        self.assertIn("sandbox-local", ctx.exception.hint)
        make_plan(auth_mode="sandbox-local", kits=["claude", "opencode"])   # fine without credential kits

    def test_agents_without_credentials_kit_get_none(self):
        p = make_plan(auth_mode="proxy-managed", agent="omp", kits=["omp"])
        self.assertEqual(p.mixin_names(), ["omp"])

    def test_host_browser_appends_chrome_host_and_its_port_argument(self):
        p = make_plan(host_browser=HostBrowserConfig(enabled=True, port=9333),
                      kit_args={"agy-credentials.auth_method": "gcp", "chrome-host.host_port": "1"})
        self.assertEqual(p.mixin_names()[-1], "chrome-host")
        self.assertEqual(p.kit_args, ("agy-credentials.auth_method=gcp", "chrome-host.host_port=9333"))

    def test_host_browser_requires_chrome_devtools(self):
        with self.assertRaises(ConfigError) as ctx:
            make_plan(kits=["claude"], host_browser=HostBrowserConfig(enabled=True))
        self.assertIn("kits add chrome-devtools", ctx.exception.hint)

    def test_env_and_ports_pass_through_unchanged(self):
        p = make_plan(env=["A=1", "ANTHROPIC_API_KEY=x"], ports=["3000:3000"])
        self.assertEqual(p.env, ("A=1", "ANTHROPIC_API_KEY=x"))
        self.assertEqual(p.ports, ("3000:3000",))

    def test_disk_passes_through_and_defaults_to_none(self):
        self.assertEqual(make_plan(disk="30g").disk, "30g")
        self.assertIsNone(make_plan().disk)

    def test_duplicate_kits_are_attached_once(self):
        p = make_plan(kits=["claude", "claude", "chrome-devtools"])
        self.assertEqual(p.mixin_names(), ["claude", "chrome-devtools"])


class TestPlanMetadata(unittest.TestCase):
    def test_plan_records_the_tool_version(self):
        self.assertEqual(make_plan().agy_version, compose.__version__)


class TestSsh(unittest.TestCase):
    SERVER = SshConfig(server=SshServerConfig(port=22022, authorized_keys="./keys"))

    def test_server_appends_the_kit_its_inside_port_and_the_port_mapping(self):
        p = make_plan(ports=["3000:3000"], ssh=self.SERVER, host_browser=HostBrowserConfig(enabled=True))
        self.assertEqual(p.mixin_names(), ["claude", "chrome-devtools", "chrome-host", "ssh-server"])
        self.assertIn("ssh-server.port=2222", p.kit_args)
        self.assertEqual(p.ports, ("3000:3000", "22022:2222"))

    def test_reach_alone_changes_nothing_in_the_composition(self):
        p = make_plan(ssh=SshConfig(reach={"registry": "../registry"}))
        self.assertEqual(p.mixin_names(), ["claude", "chrome-devtools"])
        self.assertEqual(p.ports, ())
        self.assertEqual(compose.ports_for(AgyConfig(project_name="d")), ())

    def test_the_ssh_host_port_may_not_collide_with_ports(self):
        with self.assertRaises(ConfigError):
            make_plan(ports=["22022:8080"], ssh=self.SERVER)
