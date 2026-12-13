"""Project-scoped Compose CLI. All resources must carry two matching labels."""

import os
import subprocess
from contextlib import contextmanager
from time import monotonic
from uuid import uuid4

from . import catalog, parity
from . import compose_config as cfg
from .images import require
from .native import Local
from .runtime import elapsed


def environment(settings):
    allow = ("PATH", "HOME", "LANG", "TMPDIR")
    return {**{k: os.environ[k] for k in allow if k in os.environ}, **settings}


class Project(Local):
    def __init__(self, ctx, profiles, run_id=None):
        super().__init__(ctx)
        if run_id is not None:
            self.run_id = run_id
        self.name = cfg.project_name(self.run_id)
        self.network = self.name + "_" + cfg.NETWORK
        self.volume = self.name + "_" + cfg.VOLUME
        require(profiles and set(profiles) <= set(cfg.PROFILES.values()) | {"*"}, "profiles")
        self.profiles = profiles
        self.keys = parity.identities()
        self.report = dict(
            project=self.name,
            profiles=profiles,
            checks=[],
            jobs=[],
            timings={},
            samples=[],
            requests=[],
            lifecycle=[],
            cleanup=False,
        )

    def compose(self, *args, stdin=None, timeout=70, entry_profiles=None):
        flags = [
            x
            for p in (self.profiles if entry_profiles is None else entry_profiles)
            for x in ("--profile", p)
        ]
        cmd = [
            "docker",
            "--context",
            self.ctx,
            "compose",
            "--ansi",
            "never",
            "--env-file",
            "/dev/null",
            "--project-directory",
            str(cfg.FILE.absolute().parent),
            "-f",
            str(cfg.FILE.absolute()),
            *catalog.extra_files(),
            "-p",
            self.name,
            *flags,
            *args,
        ]
        proc = subprocess.run(
            cmd,
            text=True,
            input=stdin if stdin is not None else "",
            capture_output=True,
            timeout=timeout,
            env=environment(self.keys.settings(limit=1, window=parity.WINDOW)),
        )
        if proc.returncode:
            print("Compose failed", args[0], proc.returncode, flush=True)
            error = RuntimeError("compose command")
            error.returncode = proc.returncode
            raise error
        return proc.stdout.strip()

    def ids(self, kind):
        require(kind in ("container", "network", "volume"), "resource")
        options = ["-q"] if kind == "volume" else ["-q", "--no-trunc"]
        if kind == "container":
            options.append("-a")

        def query(key):
            return set(
                self.docker(
                    kind, "ls", *options, "--filter", f"label={key}={self.name}"
                ).splitlines()
            )

        items = query(cfg.PROJECT)
        require(items == query(cfg.LABEL), "resource owner mismatch")
        if kind == "volume":
            require(items <= {self.volume}, "volume name")
        return items

    def resources_now(self):
        return {kind: self.ids(kind) for kind in ("container", "network", "volume")}

    def assert_fresh(self):
        require(not any(self.resources_now().values()), "project collision")
        for kind, name in (("network", self.network), ("volume", self.volume)):
            existing = self.docker(
                kind, "ls", "--format", "{{.Name}}", "--filter", "name=" + name
            )
            require(name not in existing.splitlines(), "resource collision")

    def service_id(self, name):
        require(name in cfg.PROFILES, "service")
        cid = self.compose("ps", "-q", name)
        require(cid in self.ids("container"), "missing service")
        return cid

    def down(self):
        before = self.resources_now()
        if before["container"] or before["network"]:
            start = monotonic()
            self.compose("down", "--timeout", "15", entry_profiles=["*"], timeout=90)
            self.report["timings"]["down_ms"] = elapsed(start)
            for cid in self.ids("container"):
                require(cid in before["container"], "concurrent creation")
                self.docker("container", "rm", "-f", cid)
        require(not self.ids("container") and not self.ids("network"), "incomplete down")

    def cleanup(self):
        self.down()
        if self.ids("volume"):
            require("evaluation" in self.profiles, "volume outside test")
            self.docker("volume", "rm", self.volume)
        require(not any(self.resources_now().values()), "cleanup")
        self.report["cleanup"] = True

    @contextmanager
    def isolated(self):
        self.assert_fresh()
        try:
            yield self
        finally:
            self.cleanup()

    def job(self, service, args, stdin=None, helper=False):
        require(service in (cfg.WRITER, cfg.READER, cfg.CLIENT), "job")
        name = self.name + "-" + uuid4().hex[:12]
        override = ["--entrypoint", "python"] if helper else []
        t = monotonic()
        output = self.compose(
            "run",
            "-T",
            "--no-deps",
            "--pull",
            "never",
            "--name",
            name,
            *override,
            service,
            *args,
            stdin=stdin,
            timeout=180,
        )
        duration = elapsed(t)
        cid = self.docker("inspect", "--type", "container", "--format", "{{.Id}}", name)
        cfg.inspect_service(self, service, cid, args, entry=["python"] if helper else None)
        result = self.docker(
            "inspect",
            "--type",
            "container",
            "--format",
            "{{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}}",
            cid,
        )
        require(result == "exited false 0", "job exit")
        self.report["jobs"].append(
            dict(
                service=service,
                command="read" if helper else args[0],
                duration_ms=duration,
                container=cid,
                exit_code=0,
                oom_killed=False,
            )
        )
        self.docker("container", "rm", cid)
        return output
