#!/usr/bin/env python3
import re
import sys
from pathlib import Path

project = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()

if not (project / "nb4a.properties").is_file():
    raise SystemExit("nb4a.properties not found in " + str(project))

props = (project / "nb4a.properties").read_text(encoding="utf-8")
ver = re.search(r"(?m)^VERSION_NAME=([0-9A-Za-z._+-]+)[ \t]*$", props)
if not ver:
    raise SystemExit("VERSION_NAME missing in nb4a.properties")
print("Source version:", ver.group(1))

edits = {
    'app/build.gradle.kts': [
        (r'''android {
''', r'''// Only the small TUN helper runs through su. Keep the Go core in the normal app process.
val rootTunNdk = androidComponents.sdkComponents.ndkDirectory
val rootTunDir = layout.buildDirectory.dir("rootTun")
val buildRootTun by tasks.registering(Exec::class) {
    inputs.dir("src/main/jni")
    outputs.dir(rootTunDir.map { it.dir("libs") })
    val makefile = file("src/main/jni/Android.mk")
    doFirst {
        val script = if (System.getProperty("os.name").startsWith("Windows")) "ndk-build.cmd" else "ndk-build"
        val out = rootTunDir.get().asFile
        commandLine(rootTunNdk.get().file(script).asFile, "NDK_PROJECT_PATH=null",
            "APP_BUILD_SCRIPT=$makefile", "NDK_OUT=$out/obj", "NDK_LIBS_OUT=$out/libs",
            "APP_ABI=arm64-v8a armeabi-v7a x86_64", "APP_PLATFORM=android-24")
    }
}
val packageRootTun by tasks.registering(Sync::class) {
    from(buildRootTun)
    rename("thronetun", "libthronetun.so")
    into(rootTunDir.map { it.dir("jniLibs") })
}

android {
    ndkVersion = "28.2.13676358"
'''),
        (r'''        assets.srcDir(generatedLicenseAssets)
''', r'''        assets.srcDir(generatedLicenseAssets)
        jniLibs.srcDir(packageRootTun)
'''),
        (r'''    dependsOn(generateRootLicenseAsset)
''', r'''    dependsOn(generateRootLicenseAsset, packageRootTun)
'''),
    ],
    'app/src/main/java/io/nekohasekai/sagernet/Constants.kt': [
        (r'''    const val MODE_PROXY = "proxy"
''', r'''    const val MODE_PROXY = "proxy"
    const val MODE_ROOT = "root"
'''),
    ],
    'app/src/main/java/io/nekohasekai/sagernet/bg/SagerConnection.kt': [
        (r'''                Key.MODE_PROXY -> ProxyService::class
''', r'''                Key.MODE_PROXY, Key.MODE_ROOT -> ProxyService::class
'''),
    ],
    'app/src/main/java/io/nekohasekai/sagernet/bg/proto/ProxyInstance.kt': [
        (r'''import io.nekohasekai.sagernet.bg.BaseService
''', r'''import io.nekohasekai.sagernet.Key
import io.nekohasekai.sagernet.bg.BaseService
import io.nekohasekai.sagernet.bg.ProxyService
'''),
        (r'''import io.nekohasekai.sagernet.database.ProxyEntity
''', r'''import io.nekohasekai.sagernet.database.DataStore
import io.nekohasekai.sagernet.database.ProxyEntity
'''),
        (r'''import io.nekohasekai.sagernet.outbound.config.AutoSelectorBuild
''', r'''import io.nekohasekai.sagernet.outbound.config.AutoSelectorBuild
import io.throneproj.mobile.Mobile
'''),
        (r'''    override fun launch() {
''', r'''    private var rootTunnel: RootTunnel? = null

    override suspend fun loadConfig() {
        val proxy = service as? ProxyService
        if (proxy == null || DataStore.serviceMode != Key.MODE_ROOT) return super.loadConfig()
        val tunnel = RootTunnel(proxy)
        rootTunnel = tunnel
        core = core.copy(coreConfig = rootTunConfig(core.coreConfig))
        tunnel.prepare()
        box = Mobile.newInstance(tunnel, core.toStartOptions(config.autoSelector))
    }

    override fun launch() {
'''),
        (r'''        super.launch() // start box
''', r'''        super.launch() // start box
        rootTunnel?.activate()
'''),
        (r'''        var closeError: Throwable? = null
''', r'''        var closeError = runCatching { rootTunnel?.close() }.exceptionOrNull()
'''),
        (r'''        } catch (error: Throwable) {
            closeError = error
''', r'''        } catch (error: Throwable) {
            if (closeError == null) closeError = error else closeError.addSuppressed(error)
'''),
    ],
    'app/src/main/java/io/nekohasekai/sagernet/ktx/Nets.kt': [
        (r'''fun appRequestsViaProxy(): Boolean = DataStore.netUseProxy || DataStore.serviceMode == Key.MODE_PROXY || DataStore.killSwitch
''', r'''fun appRequestsViaProxy(): Boolean = DataStore.netUseProxy || DataStore.serviceMode != Key.MODE_VPN || DataStore.killSwitch
'''),
    ],
    'app/src/main/java/io/nekohasekai/sagernet/ui/settings/DiagnosticsCapture.kt': [
        (r'''                "tun" to (DataStore.serviceMode == Key.MODE_VPN),
''', r'''                "tun" to (DataStore.serviceMode != Key.MODE_PROXY),
'''),
    ],
    'app/src/main/java/io/nekohasekai/sagernet/ui/settings/GeneralSettingsScreens.kt': [
        (r'''        val serviceMode = pref<Preference>(Key.SERVICE_MODE)
''', r'''        val serviceMode = pref<SimpleMenuPreference>(Key.SERVICE_MODE)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            serviceMode.entryValues = serviceMode.entryValues.toList().plus(Key.MODE_ROOT).toTypedArray()
            serviceMode.entries = serviceMode.entries.toList().plus(getString(R.string.service_mode_root)).toTypedArray()
            serviceMode.value = DataStore.serviceMode
        }
'''),
    ],
    'app/src/main/java/io/nekohasekai/sagernet/ui/settings/NetworkSettingsScreens.kt': [
        (r'''            if (disabled && DataStore.serviceMode == Key.MODE_PROXY) {
''', r'''            if (disabled && DataStore.serviceMode != Key.MODE_VPN) {
'''),
    ],
    'app/src/main/res/values-fa/strings.xml': [
        (r'''    <string name="service_mode">حالت سرویس</string>
''', r'''    <string name="service_mode">حالت سرویس</string>
    <string name="service_mode_root">پراکسی سیستم (روت)</string>
    <string name="root_proxy_failed">پراکسی سیستم راه‌اندازی نشد. دسترسی روت در Magisk یا KernelSU و پشتیبانی از TUN را بررسی کنید.</string>
    <string name="root_proxy_lost">ارتباط با پردازش روت قطع شد و پراکسی سیستم متوقف شد.</string>
'''),
    ],
    'app/src/main/res/values-ru/strings.xml': [
        (r'''<string name="service_mode_proxy">Только прокси</string>
''', r'''<string name="service_mode_root">Системный прокси (root)</string>
    <string name="root_proxy_failed">Не удалось запустить системный прокси. Проверьте доступ к root в Magisk или KernelSU и поддержку TUN.</string>
    <string name="root_proxy_lost">Системный прокси остановлен, так как связь с root-процессом потеряна.</string>
    <string name="service_mode_proxy">Только прокси</string>
'''),
    ],
    'app/src/main/res/values-zh-rCN/strings.xml': [
        (r'''    <string name="service_mode">运行模式</string>
''', r'''    <string name="service_mode">运行模式</string>
    <string name="service_mode_root">系统代理 (root)</string>
    <string name="root_proxy_failed">无法启动系统代理。请检查 Magisk 或 KernelSU 的 root 权限及 TUN 支持。</string>
    <string name="root_proxy_lost">与 root 进程的连接已断开，系统代理已停止。</string>
'''),
    ],
    'app/src/main/res/values/strings.xml': [
        (r'''    <string name="service_mode">Service mode</string>
''', r'''    <string name="service_mode">Service mode</string>
    <string name="service_mode_root">System proxy (root)</string>
    <string name="root_proxy_failed">Cannot start system proxy. Check root access in Magisk or KernelSU and TUN support.</string>
    <string name="root_proxy_lost">System proxy stopped because the root connection closed.</string>
'''),
    ],
}

new_files = {
    'app/src/main/java/io/nekohasekai/sagernet/bg/proto/RootTunnel.kt': r'''package io.nekohasekai.sagernet.bg.proto

import android.net.LocalServerSocket
import android.net.LocalSocket
import android.os.Build
import android.os.ParcelFileDescriptor
import android.os.Process
import android.os.SystemClock
import android.system.Os
import android.system.OsConstants
import android.system.StructPollfd
import io.nekohasekai.sagernet.R
import io.nekohasekai.sagernet.bg.CoreRuntime
import io.nekohasekai.sagernet.bg.ProxyService
import io.nekohasekai.sagernet.ktx.Logs
import io.nekohasekai.sagernet.ktx.runOnIoDispatcher
import io.nekohasekai.sagernet.ktx.runOnMainDispatcher
import io.nekohasekai.sagernet.outbound.config.Tags
import io.nekohasekai.sagernet.outbound.json.JsonArray
import io.nekohasekai.sagernet.outbound.json.JsonInput
import io.nekohasekai.sagernet.outbound.json.JsonObject
import io.nekohasekai.sagernet.outbound.json.jsonObjectOf
import io.throneproj.mobile.PlatformInterface
import io.throneproj.mobile.TunOptions
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import java.io.Closeable
import java.io.File
import java.util.UUID
import java.util.concurrent.TimeUnit

/** Change only the running copy, including when a full custom config already has a tun. */
internal fun rootTunConfig(config: String): String {
    val core = checkNotNull(JsonInput.parseObjectOrNull(config))
    val inbounds = core.array("inbounds")
    val tunnels = inbounds.filterIsInstance<JsonObject>().filter { it.string("type") == "tun" }
    require(tunnels.size <= 1) { "Root mode supports a single TUN inbound" }
    val tun = tunnels.firstOrNull() ?: jsonObjectOf("type" to "tun", "tag" to Tags.TUN_IN).also {
        inbounds.add(it)
    }
    // root_tun.c provides both families and handles routing outside Android's VpnService.
    tun["address"] = JsonArray.of("172.19.0.1/30", "fdfe:dcba:9876::1/126")
    tun["mtu"] = 1500
    tun["auto_route"] = false
    tun["auto_redirect"] = false
    tun.remove("platform")
    tun.remove("stack") // The kernel-based system stack would also need routes for Throne itself.
    core["inbounds"] = inbounds
    return core.toCompact()
}

/** One control socket and one descriptor per main box. Test boxes keep the normal platform. */
internal class RootTunnel(private val service: ProxyService) : PlatformInterface by CoreRuntime.platform, Closeable {
    private var helper: java.lang.Process? = null
    private var control: LocalSocket? = null
    private var tun: ParcelFileDescriptor? = null
    @Volatile private var opened = false
    @Volatile private var closed = false
    private val failure = service.getString(R.string.root_proxy_failed)

    suspend fun prepare() {
        check(Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) { failure }
        val name = "throne-${UUID.randomUUID()}"
        val bin = File(checkNotNull(service.applicationInfo.nativeLibraryDir) { failure }, "libthronetun.so")
        check(bin.canExecute() && '\'' !in bin.path) { failure }
        LocalServerSocket(name).use { server ->
            val process = try {
                ProcessBuilder("su", "-c", "exec '$bin' $name ${Process.myUid()}").redirectErrorStream(true).start()
            } catch (e: java.io.IOException) {
                throw IllegalStateException(failure, e)
            }
            helper = process
            val poll = StructPollfd().apply {
                fd = server.fileDescriptor
                events = OsConstants.POLLIN.toShort()
            }
            // A root manager may show a prompt. Stop must still cancel the start.
            val deadline = SystemClock.elapsedRealtime() + 60_000
            while (Os.poll(arrayOf(poll), 200) == 0) {
                currentCoroutineContext().ensureActive()
                check(process.isAlive && SystemClock.elapsedRealtime() < deadline) { failure }
            }
            val socket = server.accept()
            control = socket
            check(socket.peerCredentials.uid == 0) { failure }
            socket.soTimeout = 10_000
            check(socket.inputStream.read() == 'T'.code) { failure }
            val descriptor = checkNotNull(socket.ancillaryFileDescriptors?.singleOrNull()) { failure }
            try {
                tun = ParcelFileDescriptor.dup(descriptor)
            } finally {
                Os.close(descriptor)
            }
        }
    }

    override fun openTun(options: TunOptions): Int {
        val fd = checkNotNull(tun).fd
        opened = true
        return fd
    }

    fun activate() {
        check(opened) { failure }
        val socket = checkNotNull(control)
        socket.outputStream.write('A'.code)
        check(socket.inputStream.read() == 'R'.code) { failure }
        socket.soTimeout = 0
        runOnIoDispatcher {
            runCatching { socket.inputStream.read() }
            runOnMainDispatcher {
                if (!closed && service.data.state.canStop) service.failRunner(service.getString(R.string.root_proxy_lost))
            }
        }
    }

    override fun close() {
        closed = true
        runCatching { control?.shutdownOutput() }
        runCatching { control?.close() }.onFailure { Logs.w(it) }
        runCatching { tun?.close() }.onFailure { Logs.w(it) }
        val process = helper ?: return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            if (control == null || !process.waitFor(3, TimeUnit.SECONDS)) process.destroy()
            else if (process.exitValue() != 0) Logs.w("Root TUN helper exited with ${process.exitValue()}")
        }
    }
}
''',
    'app/src/main/jni/Android.mk': r'''LOCAL_PATH := $(call my-dir)
include $(CLEAR_VARS)
# Package the PIE alongside the core so Android installs it in nativeLibraryDir.
LOCAL_MODULE := thronetun
LOCAL_SRC_FILES := root_tun.c
LOCAL_CFLAGS := -Wall -Wextra -Werror
include $(BUILD_EXECUTABLE)
''',
    'app/src/main/jni/root_tun.c': r'''// The only privileged part of root mode. No profile data or shell commands
// are accepted from the client. A non-persistent TUN owns all the routes.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/if_tun.h>
#include <net/if.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

// Let a root manager stopping the helper trigger the same rollback as EOF.
static volatile sig_atomic_t control_fd = -1;
static void stop_session(int signo) {
    (void)signo;
    int saved = errno;
    shutdown(control_fd, SHUT_RDWR);
    errno = saved;
}

static int run_ip(char *const args[]) {
    pid_t pid = fork();
    if (pid < 0) return -1;
    if (!pid) {
        execv("/system/bin/ip", args);
        _exit(127);
    }
    int status;
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR) return -1;
    }
    return WIFEXITED(status) && WEXITSTATUS(status) == 0 ? 0 : -1;
}
#define IP(...) run_ip((char *const[]){"ip", __VA_ARGS__, NULL})

static int send_tun(int sock, int tun) {
    char ready = 'T';
    struct iovec vec = {&ready, 1};
    union { struct cmsghdr align; char data[CMSG_SPACE(sizeof(int))]; } control = {0};
    struct msghdr msg = {
        .msg_iov = &vec, .msg_iovlen = 1,
        .msg_control = control.data, .msg_controllen = sizeof(control.data),
    };
    struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
    c->cmsg_level = SOL_SOCKET;
    c->cmsg_type = SCM_RIGHTS;
    c->cmsg_len = CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(c), &tun, sizeof(tun));
    return sendmsg(sock, &msg, MSG_NOSIGNAL) == 1 ? 0 : -1;
}

static int session(int sock, unsigned uid) {
    int tun = open("/dev/tun", O_RDWR | O_CLOEXEC | O_NONBLOCK);
    if (tun < 0) tun = open("/dev/net/tun", O_RDWR | O_CLOEXEC | O_NONBLOCK);
    if (tun < 0) return 1;
    struct ifreq req = {0};
    strcpy(req.ifr_name, "throne%d");
    req.ifr_flags = (short)(IFF_TUN | IFF_NO_PI | IFF_TUN_EXCL);
    if (ioctl(tun, TUNSETIFF, &req) < 0) return 1;
    char *dev = req.ifr_name;
    unsigned index = if_nametoindex(dev);
    if (!index) return 1;
    // Keep this table separate from netd's per-network tables. No default
    // routes in main, no firewall changes and no flushing other apps' rules.
    char table[16], below[32], above[32];
    snprintf(table, sizeof(table), "%u", 1000000000U + index);
    snprintf(below, sizeof(below), "0-%u", uid - 1);
    snprintf(above, sizeof(above), "%u-4294967294", uid + 1);
    if (IP("link", "set", "dev", dev, "mtu", "1500", "up") ||
        IP("-4", "addr", "add", "172.19.0.1/32", "dev", dev) ||
        IP("-6", "addr", "add", "fdfe:dcba:9876::1/128", "dev", dev, "nodad")) return 1;

    // Unicast only. Leave multicast, limited broadcast and IPv6 link-local
    // to Android, including neighbour discovery and router advertisements.
    char *v4[] = {"0.0.0.0/1", "128.0.0.0/2", "192.0.0.0/3", NULL};
    char *v6[] = {"::/1", "8000::/2", "c000::/3", "e000::/4", "f000::/5", "f800::/6", "fc00::/7", NULL};
    for (char **r = v4; *r; ++r)
        if (IP("-4", "route", "add", *r, "dev", dev, "table", table)) return 1;
    for (char **r = v6; *r; ++r)
        if (IP("-6", "route", "add", *r, "dev", dev, "table", table)) return 1;
    if (send_tun(sock, tun)) return 1;

    // Wait until sing-box has started reading the fd. iif lo limits this
    // to local traffic. Exclude only Throne's UID so the core can dial out.
    char cmd;
    if (read(sock, &cmd, 1) != 1 || cmd != 'A') return 1;
    char *families[] = {"-4", "-4", "-6", "-6"};
    char *ranges[] = {below, above, below, above};
    int installed = 0, result = 1;
    for (; installed < 4; ++installed) {
        if (IP(families[installed], "rule", "add", "pref", "9000", "iif", "lo",
               "uidrange", ranges[installed], "lookup", table)) break;
    }
    if (installed == 4 && send(sock, "R", 1, MSG_NOSIGNAL) == 1) {
        // EOF also covers an app crash or a force stop.
        result = read(sock, &cmd, 1) < 0;
    }
    while (installed > 0) {
        --installed;
        if (IP(families[installed], "rule", "del", "pref", "9000", "iif", "lo",
               "uidrange", ranges[installed], "lookup", table)) result = 1;
    }
    return result;
}

int main(int argc, char **argv) {
    if (argc != 3 || geteuid() != 0) return 1;
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    size_t size = strlen(argv[1]);
    if (size == 0 || size >= sizeof(addr.sun_path)) return 1;
    memcpy(addr.sun_path + 1, argv[1], size);
    int sock = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (sock < 0 || connect(sock, (struct sockaddr *)&addr,
            offsetof(struct sockaddr_un, sun_path) + 1 + size)) return 1;
    struct ucred peer;
    socklen_t len = sizeof(peer);
    if (getsockopt(sock, SOL_SOCKET, SO_PEERCRED, &peer, &len) ||
        peer.uid < 10000 || peer.uid != strtoul(argv[2], NULL, 10)) return 1;
    control_fd = sock;
    signal(SIGTERM, stop_session);
    signal(SIGHUP, stop_session);
    return session(sock, peer.uid);
}
''',
}

present = [name for name in new_files if (project / name).exists()]
already = bool(present)

if already and any(
    not (project / n).is_file() or (project / n).read_text(encoding="utf-8") != s
    for n, s in new_files.items()
):
    raise SystemExit("Partial or different root patch detected. Use clean sources.")

for name, changes in edits.items():
    path = project / name
    if not path.is_file():
        if "/values-" in name:
            continue
        raise SystemExit("Missing file in this revision: " + name)
    text = path.read_text(encoding="utf-8")

    if name.endswith("/strings.xml") and not already:
        if any(k in text for k in (
            'name="service_mode_root"',
            'name="root_proxy_failed"',
            'name="root_proxy_lost"',
        )):
            raise SystemExit("Root strings already present in " + name)
        old, new = changes[0]
        if old not in text:
            if text.count("</resources>") != 1:
                raise SystemExit("Cannot find </resources> in " + name)
            changes = [("</resources>", new.replace(old, "") + "</resources>")]

    if already:
        if name.endswith("/strings.xml"):
            if not all(
                text.count('name="' + k + '"') == 1
                for k in ("service_mode_root", "root_proxy_failed", "root_proxy_lost")
            ):
                raise SystemExit("Incomplete patch in " + name)
        elif any(new not in text for _, new in changes):
            raise SystemExit("Incomplete patch in " + name)
        continue

    if any(k in text for k in (
        "Key.MODE_ROOT",
        "const val MODE_ROOT",
        "rootTunnel?.",
        'name="service_mode_root"',
        "val buildRootTun ",
    )):
        raise SystemExit("Another root implementation already present in " + name)

    for old, new in changes:
        if text.count(old) != 1:
            raise SystemExit(
                f"Anchor changed in {name}: {old.strip()[:95]!r} — patch needs updating"
            )
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")

if not already:
    for name, data in new_files.items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")
    print("Root patch applied.")
else:
    print("Root patch already present; nothing to do.")
