// SPDX-License-Identifier: GPL-2.0-only
import { WEB_ORIGIN, LOGIN_POPUP, TAKE_LINK, isLoginLink, isExternalLink, browserDestination } from '../runtime/BrowserLinks';
import { CHAT_ACTIVITY, activityLabel } from '../runtime/ChatActivity';
import { launchBrowser } from '../runtime/ExternalApps';
import { BrowserSession, MiniBrowser } from '../components/MiniBrowser';
import { PortRule, portRules, portError, localPort, previewLink } from '../runtime/Ports';
import { NetworkMonitor } from '../runtime/NetworkMonitor';
import { keepDraft, startupSteps, startupStep, recoveryAction, servicePhase } from '../runtime/Startup';
import { SleepRequest, resumeProbe } from '../runtime/LinuxSleep';
import { pasteboard, systemDateTime } from '@kit.BasicServicesKit';
import { common } from '@kit.AbilityKit';
import { KeyboardAvoidMode, SymbolGlyphModifier } from '@kit.ArkUI';
import { webview } from '@kit.ArkWeb';
import { picker } from '@kit.CoreFileKit';
import guest from 'libharmosail.so';
import { THEME_OBSERVER, frameDark, themeMessage } from '../theme/WebTheme';
import { AppPalette, makePalette, updateWindow } from '../theme/Appearance';
import { BrokerEvent, TerminalSession, TerminalSessions, LinuxInfo } from '../input/TerminalSessions';
import { hasBundledDesktop, prepareBundledDesktop } from '../storage/DesktopStarter';
import { startSpaceNotice } from '../storage/StartSpace';
import { WorkspacePane } from '../components/WorkspacePane';
import { FilePreview, Folder, emptyFolder } from '../runtime/FileView';
import { Workspace } from '../runtime/Workspace';
import { SettingsPanel } from '../components/SettingsPanel';
import { AI_NOTICE, ChatNavigation, CompactNavigation, DESTINATIONS, FLOATING_TABS, NavigationBar, TAB_HEIGHT, TAB_INSET } from '../components/NavigationBar';
import { TerminalPane } from '../components/TerminalPane';
import { savePrivacyConsent } from '../privacy/PrivacyPolicy';

PersistentStorage.persistProp<number>('dshMemory', 1536);
PersistentStorage.persistProp<number>('dshCpus', 0);
PersistentStorage.persistProp<number>('terminalFontSize', 14);
PersistentStorage.persistProp<boolean>('systemBrowser', false);
const ORIGIN = WEB_ORIGIN + '/';
let engineStarted = false;

function elapsedMs(): number {
  return systemDateTime.getUptime(systemDateTime.TimeType.STARTUP);
}

@Entry
@Component
struct Index {
  @StorageLink('appPalette') p: AppPalette = makePalette('blue', true);
  @StorageLink('dshMemory') memory: number = 1536;
  @StorageLink('dshCpus') cpus: number = 0;
  @StorageLink('linuxResumedAt') @Watch('verifyWake') resumedAt: number = 0;
  @State suspending: boolean = false;
  @State resumeNote: string = '';
  private sleepRequest: SleepRequest = new SleepRequest();
  @State @Watch('tabChanged') tab: number = 0;
  @StorageLink('umlForeground') @Watch('foregroundChanged') foreground: boolean = true;
  @State @Watch('updateFrame') webMode: string = 'system';
  @StorageLink('systemBrowser') systemBrowser: boolean = false;
  @State private browser: BrowserSession | undefined = undefined;
  @State offline: boolean = false;
  @State offlineLogin: boolean = false;
  @State offlineDismissed: boolean = false;
  private network: NetworkMonitor = new NetworkMonitor((offline: boolean) => {
    this.offline = offline;
    if (!offline) {
      this.offlineDismissed = false;
      this.offlineLogin = false;
    }
  });
  private linkRequest: number = 0;
  @State phase: string = 'disk';
  @State detail: string = '';
  @State launch: string = '';
  @State @Watch('updateFrame') webError: boolean = false;
  @State private draft: string = '';
  @State private editingDraft: boolean = false;
  @State private copyingDraft: boolean = false;
  @State private slowPage: boolean = false;
  private pageStarted: number = 0;
  @State loadingPage: boolean = false;
  @State ports: PortRule[] = [];
  @State online: boolean = false;
  @State @Watch('updateFrame') lowSpace: boolean = false;
  @State info: LinuxInfo | undefined = undefined;
  @State folder: Folder = emptyFolder();
  @State fileDetails: boolean = false;
  @State query: string = '';
  private history: string[] = [];
  @StorageLink('keyboardVisible') keyboard: boolean = false;
  private bar: NavigationBar = new NavigationBar();
  private hiddenBar: NavigationBar = new NavigationBar(true);
  @State fileHint: string = '';
  @State busy: boolean = false;
  @State operation: string = '';
  @State progress: number = -1;
  @State terminalName: string = '';
  @State unread: boolean = false;
  @State drawer: boolean = false;
  @State navigationOpen: boolean = false;
  @State activity: string = '';
  @State chatWidth: number = 0;
  @State chatHeight: number = 0;
  private noticeShown: boolean = false;
  @State trail: string[] = ['设置'];
  @State wide: boolean = false;
  @State notices: string[] = [];
  private web: webview.WebviewController = new webview.WebviewController();
  private timer: number = -1;
  private ticket: number = 0;
  private deadline: number = 0;
  @State diskMs: number = 0;
  @State linuxMs: number = 0;
  @State serviceMs: number = 0;
  @State pageMs: number = 0;
  private milestone: number = 0;
  private startedAt: number = 0;
  @State restartSample: boolean = false;
  @State totalMs: number = 0;
  private sessions: TerminalSessions = this.newChannel();

  private frame(): AppPalette {
    const dark = frameDark(this.p.dark, this.tab === 0 && !this.webError && !this.lowSpace, this.webMode);
    return dark === this.p.dark ? this.p : makePalette(AppStorage.get<string>('appearanceAccent') ?? 'blue', dark);
  }

  private updateFrame(): void {
    const mode = this.tab === 0 && !this.webError && !this.lowSpace ? this.webMode : 'system';
    if (mode === (AppStorage.get<string>('chatFrameMode') ?? 'system')) return;
    AppStorage.setOrCreate<string>('chatFrameMode', mode);
    updateWindow(this.context(), this.p);
  }

  private reload(): void {
    if (!this.launch || this.lowSpace) return;
    this.clearLogin();
    this.pageStarted = elapsedMs();
    try {
      this.webError = false;
      this.slowPage = false;
      // After the initial token exchange, reconnect with the session cookie.
      this.web.loadUrl(this.pageMs ? ORIGIN : this.launch);
      this.loadingPage = true;
      this.tab = 0;
    } catch (_) {
      this.webError = true;
      this.toast('请重启 DSH 服务');
    }
  }

  private newChannel(): TerminalSessions {
    return new TerminalSessions(() => this.terminalChanged(), (s: string) => this.toast(s),
      (id: string, busy: boolean) => this.closeShell(id, busy));
  }

  private closeShell(id: string, busy: boolean): void {
    const channel = this.sessions;
    const session = channel.sessions.find((item: TerminalSession) => item.id === id);
    if (!session) return;
    if (!busy && !session.draft) {
      channel.close(id);
      return;
    }
    this.getUIContext().showAlertDialog({
      title: '关闭「' + session.name + '」？',
      message: busy ? '此终端仍有进程在运行。关闭可能中断任务。' : '尚未执行的输入会丢失。',
      primaryButton: { value: '保留', action: () => {} },
      secondaryButton: { value: '关闭', action: () => channel.close(id) }
    });
  }

  private toast(s: string): void {
    try { this.getUIContext().getPromptAction().showToast({ message: s }); }
    catch (_) { this.detail = s; }
  }

  private context(): common.UIAbilityContext {
    return this.getUIContext().getHostContext() as common.UIAbilityContext;
  }

  aboutToAppear(): void {
    this.getUIContext().setKeyboardAvoidMode(KeyboardAvoidMode.RESIZE);
    this.boot();
    if (this.foreground) this.network.start();
  }

  aboutToDisappear(): void {
    this.network.stop();
    this.cancelSleep();
    this.browser = undefined;
    this.clearLogin();
    AppStorage.setOrCreate<string>('chatFrameMode', 'system');
    this.ticket++;
    if (this.timer >= 0) clearInterval(this.timer);
    this.timer = -1;
  }

  onBackPress(): boolean {
    if (this.browser) {
      if (!this.browser.back()) this.dismissBrowser(this.browser);
      return true;
    }
    if (this.suspending) { this.cancelSleep(); return true; }
    if (this.navigationOpen) { this.navigationOpen = false; return true; }
    if (this.drawer) { this.drawer = false; return true; }
    if (this.tab === 3 && this.trail.length > 1) { this.trail.pop(); return true; }
    if (this.tab === 1) {
      if (this.fileDetails) { this.fileDetails = false; return true; }
      if (this.query) { this.query = ''; return true; }
      if (this.history.length && this.online && !this.busy && !this.lowSpace) {
        const previous = this.history[this.history.length - 1];
        if (previous) this.listFiles(previous, this.folder.hidden, true);
        return true;
      }
    }
    if (this.tab !== 0) { this.tab = 0; return true; }
    try {
      if (this.launch && !this.webError && this.web.accessBackward()) {
        this.web.backward();
        return true;
      }
    } catch (_) { this.webError = true; }
    return false;
  }

  private async boot(): Promise<void> {
    const t = ++this.ticket;
    this.resumeNote = '';
    this.webError = false;
    this.slowPage = false;
    this.phase = 'disk';
    this.detail = '';
    this.diskMs = this.linuxMs = this.serviceMs = this.pageMs = 0;
    this.startedAt = this.milestone = elapsedMs();
    this.totalMs = 0;
    this.restartSample = false;
    this.terminalName = '';
    this.unread = false;
    this.drawer = false;
    this.info = undefined;
    this.folder = emptyFolder();
    this.query = '';
    this.history = [];
    this.fileDetails = false;
    this.fileHint = '';
    this.operation = '';
    this.busy = false;
    this.progress = -1;
    this.sessions = this.newChannel();
    this.sessions.onService = (event: BrokerEvent) => this.serviceChanged(event);
    this.sessions.onSystemInfo = (info: LinuxInfo) => { this.info = info; };
    try {
      const ctx = this.context();
      if (ctx.resourceManager.getRawFileListSync('').includes('native-licenses')) {
        this.notices = ctx.resourceManager.getRawFileListSync('native-licenses');
      }
      if (!guest.hasNativeLinux() || !hasBundledDesktop(ctx)) {
        this.phase = 'missing';
        this.detail = '当前构建缺少 ARM64 运行库或 Alpine Linux 镜像。请安装带运行时的完整构建。';
        return;
      }
      const disk = await prepareBundledDesktop(ctx, '', true);
      if (t !== this.ticket) return;
      const warning = startSpaceNotice(ctx.filesDir, ctx.cacheDir, disk);
      if (warning) throw new Error(warning);
      this.diskMs = elapsedMs() - this.milestone;
      this.milestone = elapsedMs();
      guest.terminalStart(ctx.filesDir, this.memory, 0, disk, false, this.cpus);
      this.phase = 'linux';
      // Main thread only, after consent. Let the kernel run while ArkWeb loads.
      if (!engineStarted) {
        engineStarted = true;
        try { webview.WebviewController.initializeWebEngine(); } catch (_) {
          // Web can initialize the engine itself at first render.
        }
      }
      this.deadline = elapsedMs() + 180000;
      this.timer = setInterval(() => {
        try { this.poll(); } catch (_) {
          guest.terminalStop();
          this.failure('与 Alpine Linux 的连接已中断，请重新启动。');
        }
      }, 40);
    } catch (e) {
      this.failure((e as Error).message);
    }
  }

  private failure(message: string): void {
    if (this.timer >= 0) clearInterval(this.timer);
    this.timer = -1;
    this.cancelSleep();
    this.drawer = false;
    this.online = false;
    this.ports = [];
    this.lowSpace = false;
    this.clearLogin();
    this.webMode = 'system';
    this.webError = false;
    this.launch = '';
    this.loadingPage = false;
    this.phase = 'failed';
    this.detail = message;
  }

  private poll(): void {
    if (!guest.terminalRunning()) {
      this.failure('Alpine Linux 已退出，请重新启动。');
      return;
    }
    if (this.suspending) this.checkSleep();
    this.lowSpace = guest.terminalSpacePaused();
    if (this.lowSpace) { this.deadline = elapsedMs() + 180000; return; }
    // The Alpine console starts the broker directly. No prompt matching or
    // shell input is needed, including when the first frame spans several reads.
    this.sessions.read(guest.terminalRead());
    if (this.loadingPage && !this.webError && !this.slowPage && elapsedMs() - this.pageStarted >= 8000) {
      this.slowPage = true;
    }
    if (!this.online && elapsedMs() > this.deadline) {
      guest.terminalStop();
      this.failure('未收到 Alpine Linux 控制通道的响应，请重试。');
    }
  }

  private terminalChanged(): void {
    if (!this.online && this.sessions.ready) {
      this.linuxMs = elapsedMs() - this.milestone;
      this.milestone = elapsedMs();
      this.online = true;
      this.ports = portRules(guest.terminalTcpPorts(0, 0));
      this.phase = 'starting';
      if (this.tab === 3) this.sessions.requestSystemInfo();
      if (this.tab === 2) this.sessions.ensureShell();
      if (this.tab === 1) this.listFiles();
    }
    this.terminalName = this.sessions.active()?.name ?? '';
    this.unread = this.sessions.sessions.some((s: TerminalSession) => s.unread);
    this.sessions.onScreenChange?.();
  }

  private serviceChanged(event: BrokerEvent): void {
    this.activity = '';
    this.clearLogin();
    this.webMode = 'system';
    this.phase = servicePhase(this.phase, event.phase ?? 'failed');
    this.resumeNote = '';
    this.cancelSleep();
    if (this.phase === 'starting') {
      this.pageMs = this.serviceMs = 0;
    } else if (this.phase === 'ready') {
      this.serviceMs = elapsedMs() - this.milestone;
      this.milestone = elapsedMs();
    }
    this.detail = event.message ?? '';
    this.webError = false;
    const url = event.url ?? '';
    this.launch = this.phase === 'ready' && /^http:\/\/127\.0\.0\.1:8080\/\?token=[A-Za-z0-9_-]+$/.test(url) ? url : '';
    const mappingError = this.launch ? this.updatePorts(8080, 8080) : '';
    if (mappingError) {
      // Do not send the launch token to another app occupying the host port.
      this.launch = '';
      this.phase = 'failed';
      this.detail = '无法映射本机 8080 端口。' + mappingError;
    }
    this.pageStarted = elapsedMs();
    this.slowPage = false;
    this.loadingPage = !!this.launch;
    if (this.phase === 'ready' && !this.launch) {
      this.phase = 'failed';
      this.detail = 'DSH 返回了无法识别的本机地址。';
    }
  }

  private retry(): void {
    if (this.lowSpace) {
      if (!guest.terminalResumeForSpace()) this.toast('请先腾出至少 1.5 GiB 空间');
      return;
    }
    if (this.webError) {
      this.reload();
    } else if (this.online) {
      this.restartService();
    } else {
      this.boot();
    }
  }

  private title(): string {
    if (this.lowSpace) return '手机存储空间不足';
    if (this.webError) return '暂时无法连接 DSH';
    switch (this.phase) {
      case 'disk': return '正在准备运行环境';
      case 'ready': return this.loadingPage ? '正在加载对话页' : '运行中';
      case 'linux': return '正在启动 Alpine Linux';
      case 'starting': return '正在启动 DSH 服务';
      case 'stopping': return '正在停止服务';
      case 'stopped': return 'DSH 已停止';
      case 'interrupted': return 'DSH 服务意外退出';
      case 'failed': return this.online ? 'DSH 服务未能启动' : '环境启动失败';
      case 'missing': return '缺少 Linux 运行时';
      default: return '运行中';
    }
  }

  private clearLogin(): void {
    this.linkRequest++;
    this.offlineLogin = false;
    if (this.browser?.login) this.browser = undefined;
  }

  private dismissBrowser(session: BrowserSession): void {
    if (session !== this.browser) return;
    this.browser = undefined;
    if (session.login) this.clearLogin();
  }

  private foregroundChanged(): void {
    if (this.foreground) this.network.start();
    else this.network.stop();
  }

  private async recheckNetwork(): Promise<void> {
    const available = await this.network.check();
    if (available === false) this.toast('请连接 WLAN 或移动网络后重试');
    else if (available) this.toast('已检测到网络，请重试之前的操作');
  }

  private updatePorts(host: number, target: number): string {
    const values = guest.terminalTcpPorts(host, target);
    if (values[0] < 0) return portError(values[0]);
    this.ports = portRules(values);
    if (host !== 8080) this.syncPreviewPorts();
    return '';
  }

  private syncPreviewPorts(): Promise<boolean> {
    return this.sessions.syncPreviewPorts(this.ports.filter((rule: PortRule) =>
      rule.guest >= 1024 && rule.guest !== 8080).map((rule: PortRule) => rule.guest));
  }

  private async previewPage(link: string): Promise<void> {
    const channel = this.sessions;
    const tab = this.tab;
    const rule = this.ports.find((item: PortRule) => item.host === localPort(link));
    if (!rule || rule.host === 8080) return;
    // A loopback-only process may have started after the mapping was added.
    const ok = await this.syncPreviewPorts();
    if (channel !== this.sessions || tab !== this.tab || !this.foreground || this.browser ||
      !this.ports.some((item: PortRule) => item.host === rule.host && item.guest === rule.guest)) return;
    if (!ok) this.toast('Linux 本机转发未就绪，正在尝试直连');
    this.presentPage(link);
  }

  private async takeLink(): Promise<void> {
    const launch = this.launch;
    const request = ++this.linkRequest;
    try {
      const raw = await this.web.runJavaScript(TAKE_LINK);
      if (!launch || this.launch !== launch || request !== this.linkRequest || this.tab !== 0 || !this.foreground) return;
      const link = raw.startsWith('"') ? JSON.parse(raw) as string : raw;
      if (link) this.openBrowser(link, true);
    } catch (_) {
      if (request === this.linkRequest) this.toast('无法读取链接，请重新点击');
    }
  }

  private confirmPreview(link: string, port: number): void {
    if (port < 1024 || this.ports.some((item: PortRule) => item.host === port)) {
      this.toast('请在「设置 → 端口映射」为 Linux 端口 ' + port + ' 指定其他手机端口');
      return;
    }
    const launch = this.launch;
    this.getUIContext().showAlertDialog({
      title: '映射端口 ' + port + ' 并打开网页？',
      message: '本机其他应用也能访问这个 Linux 服务，包括仅监听 127.0.0.1 的服务。可在设置中关闭映射。',
      primaryButton: { value: '取消', action: () => {} },
      secondaryButton: { value: '映射并打开', action: () => {
        if (!launch || launch !== this.launch || !this.online || this.lowSpace) return;
        const error = this.updatePorts(port, port);
        if (error) this.toast(error);
        else this.openBrowser(link, true);
      } }
    });
  }

  private openBrowser(link: string, userGesture: boolean): void {
    if (this.browser || !this.foreground || this.tab !== 0 || !this.launch) return;
    if (!isLoginLink(link)) {
      if (!userGesture) return;
      const port = localPort(link);
      if (port) {
        const preview = previewLink(link, this.ports);
        if (!preview) return this.confirmPreview(link, port);
        this.previewPage(preview);
        return;
      } else if (!isExternalLink(link)) return;
    }
    this.presentPage(link);
  }

  private presentPage(link: string): void {
    if (!this.foreground || this.browser) return;
    const route = browserDestination(link, this.systemBrowser);
    if (route === 'blocked') return;
    if (route === 'system') {
      this.openExternal(link);
      return;
    }
    this.browser = new BrowserSession(link);
  }

  private openExternal(link: string): void {
    launchBrowser(this.context(), link).catch(() => this.toast('无法打开链接，请检查默认浏览器设置'));
  }

  private async attach(result: FileSelectorResult): Promise<void> {
    try {
      const selector = new picker.DocumentViewPicker(this.context());
      result.handleFileList(await selector.select({ maxSelectNumber: 1 }));
    } catch (_) { result.handleFileList([]); }
  }

  private async listFiles(path: string = this.folder.path, hidden: boolean = this.folder.hidden,
    returning: boolean = false): Promise<void> {
    if (!this.online || this.busy || this.lowSpace) return;
    const channel = this.sessions;
    this.busy = true;
    this.operation = '正在读取目录';
    try {
      const next = await new Workspace(channel, this.context(), path).browse(hidden);
      if (channel !== this.sessions) return;
      if (this.folder.path !== path) {
        if (returning) this.history.pop();
        else {
          if (this.history[this.history.length - 1] === path) this.history.pop();
          else this.history = this.history.slice(-63).concat([this.folder.path]);
        }
        this.query = '';
      }
      this.folder = next;
      this.fileHint = next.truncated ? '仅显示前 8192 项，搜索范围限于此列表' : '';
    } catch (e) {
      if (channel !== this.sessions) return;
      if (path === this.folder.path && hidden === this.folder.hidden) {
        // Preserve the last successful listing, search and scroll position.
        this.fileHint = (e as Error).message || '读取失败，请刷新重试。';
      } else {
        this.toast((e as Error).message);
      }
    } finally {
      if (channel === this.sessions) this.busy = false;
    }
  }

  private async preview(name: string): Promise<FilePreview> {
    if (!this.online || this.busy || this.lowSpace) throw new Error('文件通道暂不可用');
    const channel = this.sessions;
    this.busy = true;
    this.operation = '正在读取 ' + name;
    try {
      return await new Workspace(channel, this.context(), this.folder.path).preview(name);
    } finally {
      if (channel === this.sessions) this.busy = false;
    }
  }

  private async transfer(name: string): Promise<void> {
    if (!this.online || this.busy || this.lowSpace) return;
    const channel = this.sessions;
    const space = new Workspace(channel, this.context(), this.folder.path);
    let showHidden = this.folder.hidden;
    const update = (value: number): void => {
      if (channel === this.sessions) this.progress = value;
    };
    this.operation = name ? '正在导出 ' + name : '正在导入文件';
    this.busy = true;
    try {
      if (name) {
        if (await space.download(name, update)) this.toast('文件已导出');
      } else {
        const saved = await space.upload(update);
        if (saved) {
          showHidden = showHidden || saved.startsWith('.');
          this.query = '';
          this.toast('已导入 ' + saved);
        }
      }
    } catch (e) {
      if (channel !== this.sessions) return;
      channel.service('cancel');
      this.toast((e as Error).message || '传输未完成，请检查目标文件');
    } finally {
      if (channel === this.sessions) {
        this.progress = -1;
        this.busy = false;
        if (!name) this.listFiles(this.folder.path, showHidden);
      }
    }
  }

  private tabChanged(): void {
    this.navigationOpen = false;
    this.updateFrame();
    const tab = this.tab;
    if (!this.online || this.lowSpace) return;
    if (tab === 3) this.sessions.requestSystemInfo();
    if (tab === 1) this.listFiles();
    if (tab === 2) {
      this.sessions.ensureShell();
      this.terminalChanged();
    }
  }

  private confirmSleep(): void {
    this.getUIContext().showAlertDialog({
      title: '休眠 Linux 并返回桌面？',
      message: '对话和终端任务将暂停，网络连接可能超时。重新打开可从内存恢复，系统回收进程后需要重新启动。',
      primaryButton: { value: '取消', action: () => {} },
      secondaryButton: { value: '休眠', action: () => {
        if (this.suspending || this.busy || !this.launch || this.phase !== 'ready' ||
          guest.terminalSleeping() || !guest.terminalSetBackground(true)) {
          this.toast('当前无法休眠');
          return;
        }
        this.sleepRequest.begin(elapsedMs());
        this.suspending = true;
        this.resumeNote = '';
      } }
    });
  }

  private cancelSleep(): void {
    if (!this.suspending) return;
    this.sleepRequest.cancel();
    this.suspending = false;
    guest.terminalSetBackground(false);
  }

  private checkSleep(): void {
    const state = this.sleepRequest.check(elapsedMs(), guest.terminalSleepState());
    if (state === 'cancel') {
      this.cancelSleep();
      this.toast('休眠未完成，已取消');
    } else if (state === 'sleeping') {
      this.suspending = false;
      this.tab = 0;
      if (AppStorage.get<boolean>('umlForeground') === false) return;
      this.context().moveAbilityToBackground().catch(() => {
        guest.terminalSetBackground(false);
        this.toast('无法返回桌面，已唤醒 Linux');
      });
    }
  }

  private async verifyWake(): Promise<void> {
    const start = this.resumedAt;
    const ticket = this.ticket;
    this.cancelSleep();
    if (!this.launch || !start) return;
    this.resumeNote = '已唤醒 Linux，正在检查 DSH';
    const script = resumeProbe(start);
    while (elapsedMs() - start < 6000) {
      let result = '-1';
      try { result = await this.web.runJavaScript(script); } catch (_) {}
      if (ticket !== this.ticket || this.resumedAt !== start || !this.launch || this.suspending) return;
      if (result === '1') {
        this.resumeNote = '从内存恢复至 DSH 首页响应 ' + (elapsedMs() - start) + ' ms';
        return;
      }
      if (result !== '0') break;
      await new Promise<void>((resolve) => { setTimeout(resolve, 40); });
    }
    this.resumeNote = '未确认 DSH 首页响应，如页面异常请重新连接页面。';
  }

  private restartService(): void {
    this.clearLogin();
    this.webError = false;
    this.slowPage = false;
    this.startedAt = this.milestone = elapsedMs();
    this.restartSample = true;
    this.totalMs = this.pageMs = this.serviceMs = 0;
    this.sessions.service('restart_dsh');
  }

  private confirm(restart: boolean): void {
    this.getUIContext().showAlertDialog({
      title: restart ? '重启 DSH？' : '停止 DSH？',
      message: '正在执行的 AI 任务会中断，Alpine Linux 和独立终端会继续运行。',
      primaryButton: { value: '取消', action: () => {} },
      secondaryButton: { value: restart ? '重启' : '停止', action: () => {
        if (restart) this.restartService();
        else this.sessions.service('stop_dsh');
      } }
    });
  }

  private async revoke(): Promise<void> {
    try {
      await savePrivacyConsent(this.context(), '');
      await this.context().terminateSelf();
    } catch (_) { this.toast('请重试或手动退出应用'); }
  }

  @Builder
  action(label: string, run: () => void, primary: boolean = false, enabled: boolean = true) {
    Button(label).fontSize(14).height(38).padding({ left: 16, right: 16 })
      .fontColor(primary ? this.p.onAccent : this.p.foreground)
      .backgroundColor(primary ? this.p.accent : this.p.raised)
      .enabled(enabled).onClick(run)
  }

  @Builder
  connectionBar() {
    Row({ space: 6 }) {
      Text(this.offlineLogin ? '请联网后重新登录' : '离线时可用文件和终端')
        .fontSize(14).fontColor(this.frame().foreground).layoutWeight(1)
      Button('重新检测').fontSize(14).height(40).backgroundColor(this.frame().raised).fontColor(this.frame().accent)
        .onClick(() => this.recheckNetwork())
      Button({ type: ButtonType.Circle }) {
        SymbolGlyph($r('sys.symbol.xmark')).fontSize(16).fontColor([this.frame().secondary])
      }.width(40).height(40).padding(0).backgroundColor(Color.Transparent)
        .accessibilityText('关闭网络提示').onClick(() => { this.offlineDismissed = true; })
    }.width('100%').padding({ left: 14, right: 4, top: 6, bottom: 6 }).backgroundColor(this.frame().surface)
  }

  private problem(): string {
    if (this.lowSpace) return 'Linux 已暂停。请腾出至少 1.5 GiB 可用空间后恢复。';
    if (this.webError) return '重新加载不会停止终端或正在运行的任务。';
    if (this.phase === 'stopped') return '启动服务后可继续对话。文件和终端仍可使用。';
    if (this.phase === 'interrupted') return '本次回复可能未完成。请重启服务后检查对话记录，确认是否需要重新发送。文件和终端仍可使用。';
    if (/[一-龥]/.test(this.detail) && !/https?:|token=|\/data\//i.test(this.detail)) return this.detail;
    return this.online ? '请重试启动服务。文件和终端仍可使用。' : '请检查手机存储空间，再重新启动环境。';
  }

  private async copyDraft(): Promise<void> {
    const text = this.draft;
    if (!text || this.copyingDraft) return;
    this.copyingDraft = true;
    try {
      const data = pasteboard.createData(pasteboard.MIMETYPE_TEXT_PLAIN, text);
      const options = data.getProperty();
      options.shareOption = pasteboard.ShareOption.LOCALDEVICE;
      data.setProperty(options);
      await pasteboard.getSystemPasteboard().setData(data);
      if (this.draft === text) {
        this.editingDraft = false;
        this.draft = '';
      }
      this.toast('已复制，请在对话输入框中粘贴');
    } catch (_) {
      this.toast('未能复制，草稿已保留');
    } finally {
      this.copyingDraft = false;
    }
  }

  @Builder
  draftEditor() {
    Column({ space: 8 }) {
      TextArea({ text: this.draft, placeholder: '先写下你想做的事…' })
        .id('startup-draft').accessibilityText('本次对话草稿')
        .fontSize(16).fontColor(this.p.foreground).placeholderColor(this.p.muted)
        .backgroundColor(Color.Transparent).padding(6).height(108).width('100%')
        .onFocus(() => { this.editingDraft = true; })
        .onBlur(() => { this.editingDraft = false; })
        .onChange((text: string) => { this.draft = text; })
      Row({ space: 8 }) {
        if (this.draft.length > 0) {
          Text('仅本次保留').fontSize(12).fontColor(this.p.muted).layoutWeight(1)
          Button(this.phase === 'ready' && !this.loadingPage && !this.webError && !this.lowSpace ?
            '复制并打开对话' : '复制草稿')
            .fontSize(14).height(38).padding({ left: 16, right: 16 })
            .backgroundColor(this.p.accent).fontColor(this.p.onAccent)
            .enabled(!this.copyingDraft).onClick(() => { this.copyDraft(); })
        } else if (this.editingDraft && this.phase === 'ready' && !this.loadingPage) {
          this.action('进入对话', () => { this.editingDraft = false; }, true)
        } else {
          Text('草稿仅在本机临时保留，不会自动发送').fontSize(12).fontColor(this.p.secondary)
        }
      }.width('100%').justifyContent(FlexAlign.End)
    }.padding(14).backgroundColor(this.p.surface).borderRadius(22).width('100%')
  }

  @Builder
  startupTrack() {
    Row({ space: 6 }) {
      ForEach(startupSteps(this.restartSample), (label: string, index: number) => {
        Column({ space: 7 }) {
          Row().height(4).borderRadius(2).width('100%')
            .backgroundColor(index < startupStep(this.phase, this.restartSample) ||
              (this.phase === 'ready' && !this.loadingPage) ? this.p.accent :
              index === startupStep(this.phase, this.restartSample) ? this.p.secondary : this.p.border)
          Text(label).fontSize(12).fontColor(index === startupStep(this.phase, this.restartSample) ?
            this.p.accent : this.p.muted)
        }.layoutWeight(1)
      }, (label: string) => label)
    }.width('100%').constraintSize({ maxWidth: this.restartSample ? 200 : 340 })
  }

  @Builder
  statusPane() {
    Scroll() {
      Column({ space: 16 }) {
        Row({ space: 10 }) {
          Image($r('app.media.mark')).width(32).height(32).fillColor(this.p.accent).accessibilityLevel('no')
          Text('DSH Linux').fontSize(23).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
        }
        if (this.tab === 0 && (keepDraft(this.draft, this.editingDraft) ||
          (!this.lowSpace && !this.webError && startupStep(this.phase, this.restartSample) >= 0))) {
          this.draftEditor()
        }
        Text(this.phase === 'ready' && !this.loadingPage && !this.webError && !this.lowSpace ?
          '对话已就绪' : this.title()).fontSize(15).fontWeight(FontWeight.Medium).fontColor(this.p.foreground)
          .textAlign(TextAlign.Center)
        if (this.lowSpace || this.webError || this.phase === 'failed' || this.phase === 'interrupted' ||
          this.phase === 'stopped' || this.phase === 'missing') {
          Text(this.problem()).fontSize(15).lineHeight(23).textAlign(TextAlign.Center).fontColor(this.p.secondary)
          if (this.phase !== 'missing' || this.lowSpace) {
            Button(recoveryAction(this.lowSpace, this.webError, this.phase, this.online))
              .height(44).fontSize(16).backgroundColor(this.p.accent).fontColor(this.p.onAccent)
              .onClick(() => this.retry())
          }
          if (this.webError && this.online && !this.lowSpace) {
            this.action('重启服务', () => this.confirm(true))
          }
        } else if (startupStep(this.phase, this.restartSample) >= 0) {
          this.startupTrack()
          if (this.phase === 'disk' || this.phase === 'linux') {
            Text('首次准备可能较久，请保持应用打开。')
              .fontSize(14).textAlign(TextAlign.Center).fontColor(this.p.secondary)
          } else if (this.phase === 'starting') {
            Text('Linux 已就绪，可以先使用文件和终端。')
              .fontSize(14).textAlign(TextAlign.Center).fontColor(this.p.secondary)
          }
          if (this.loadingPage && this.slowPage) {
            Flex({ justifyContent: FlexAlign.Center, wrap: FlexWrap.Wrap }) {
              this.action('显示页面', () => { this.loadingPage = false; })
              this.action('重新加载', () => this.reload(), true)
            }.width('100%')
          }
        }
      }.width('100%').constraintSize({ maxWidth: 420 }).padding({ left: 24, right: 24, top: 20, bottom: 20 })
    }.width('100%').height('100%').align(Alignment.Center).backgroundColor(this.p.background)
  }

  @Builder
  conversation() {
    if (this.launch) {
      Web({ src: this.launch, controller: this.web })
        .backgroundColor(this.frame().background)
        .javaScriptAccess(true).domStorageAccess(true).fileAccess(false)
        .darkMode(this.p.dark ? WebDarkMode.On : WebDarkMode.Off).forceDarkAccess(false).multiWindowAccess(true)
        .javaScriptOnDocumentStart([{ script: LOGIN_POPUP + THEME_OBSERVER + CHAT_ACTIVITY, scriptRules: [WEB_ORIGIN] }])
        .onConsole((event) => {
          const message = event.message.getMessage();
          const activity = activityLabel(message);
          if (activity || message === 'dsh:activity:idle') {
            this.activity = activity;
            return true;
          }
          if (message === 'dsh:browser:open') {
            this.takeLink();
            return true;
          }
          if (message === 'dsh:popup:begin') {
            this.clearLogin();
            this.offlineDismissed = false;
            this.offlineLogin = true;
            this.network.check();
            return true;
          }
          if (message === 'dsh:popup:close') {
            this.clearLogin();
            return true;
          }
          if (message === 'dsh:theme:reverted') {
            if (this.tab === 0 && this.foreground && !this.loadingPage && !this.webError) {
              const label = this.webMode === 'system' ? '跟随系统' : (this.webMode === 'dark' ? '深色' : '浅色');
              this.toast('主题已切回「' + label + '」，可重新选择');
            }
            return true;
          }
          const mode = themeMessage(message);
          if (!mode) return false;
          this.webMode = mode;
          return true;
        })
        .onWindowNew((e) => {
          e.handler.setWebController(null);
          this.openBrowser(e.targetUrl, e.isUserTrigger);
        })
        .onLoadIntercept((e) => {
          const link = e.data.getRequestUrl();
          if (!e.data.isMainFrame() || link.startsWith(ORIGIN)) return false;
          this.openBrowser(link, e.data.isRequestGesture());
          return true;
        })
        .onShowFileSelector((e) => {
          this.attach(e.result);
          return true;
        })
        .onErrorReceive((e) => {
          if (this.launch && e.request.isMainFrame() && e.request.getRequestUrl().startsWith(ORIGIN)) this.webError = true;
        })
        .onHttpErrorReceive((e) => {
          if (this.launch && e.request.isMainFrame() && e.request.getRequestUrl().startsWith(ORIGIN)) this.webError = true;
        })
        .onPageEnd((e) => {
          if (!this.launch || this.webError || !e.url.startsWith(ORIGIN) || e.url.includes('token=')) return;
          this.loadingPage = false;
          if (!this.noticeShown && this.tab === 0 && this.foreground) {
            this.noticeShown = true;
            this.toast(AI_NOTICE);
          }
          if (!this.pageMs) {
            const end = elapsedMs();
            this.pageMs = end - this.milestone;
            this.totalMs = end - this.startedAt;
          }
        })
        .onRenderExited(() => { if (this.launch) this.webError = true; })
        .width('100%').height('100%')
        .visibility(this.tab === 0 && !this.lowSpace && !this.webError && !keepDraft(this.draft, this.editingDraft) ? Visibility.Visible : Visibility.Hidden)
    }
    if (this.tab === 0 && !this.chatReady()) {
      this.statusPane()
    }
  }

  @Builder
  settingsPanel() {
    SettingsPanel({
      openPreview: (link: string) => { this.previewPage(link); },
      ports: this.ports, updatePorts: (host: number, target: number) => this.updatePorts(host, target),
      trail: $trail, notices: this.notices, online: this.online && !this.lowSpace,
      status: this.title(), healthy: this.phase === 'ready' && !this.webError && !this.lowSpace && !this.loadingPage,
      phase: this.phase, info: this.info, resumeNote: this.resumeNote,
      canReload: !!this.launch && !this.lowSpace, canSleep: !!this.launch && !this.lowSpace && !this.busy && !this.webError,
      restartSample: this.restartSample, diskMs: this.diskMs, linuxMs: this.linuxMs,
      serviceMs: this.serviceMs, pageMs: this.pageMs, totalMs: this.totalMs,
      inset: this.bottomInset(), reload: () => this.reload(), retry: () => this.retry(),
      confirm: (restart: boolean) => this.confirm(restart), refresh: () => this.sessions.requestSystemInfo(),
      sleep: () => this.confirmSleep(), revoke: () => this.revoke()
    })
  }

  private bottomInset(): number {
    return this.keyboard ? 0 : TAB_INSET;
  }

  private chatReady(): boolean {
    return !!this.launch && !this.loadingPage && !this.webError && !this.lowSpace &&
      !keepDraft(this.draft, this.editingDraft);
  }

  private showTabBar(): boolean {
    return !this.keyboard && (this.tab !== 0 || !this.chatReady());
  }

  private tabStyle(index: number): BottomTabBarStyle {
    const item = DESTINATIONS[index];
    const colors = this.frame();
    const symbol: TabBarSymbol = {
      normal: new SymbolGlyphModifier(item.icon).fontColor([colors.secondary]),
      selected: new SymbolGlyphModifier(item.selected).fontColor([colors.accent])
    };
    return BottomTabBarStyle.of(symbol, index === 0 && this.chatReady() && this.activity ? this.activity : item.title).labelStyle({
      selectedColor: colors.accent, unselectedColor: colors.secondary
    });
  }

  @Builder
  mainView() {
    Tabs({ barPosition: BarPosition.End, index: this.tab }) {
      TabContent() {
        Column() {
          Stack() { this.conversation() }.width('100%').layoutWeight(1)
            .onSizeChange((_old: SizeOptions, size: SizeOptions) => {
              this.chatWidth = Number(size.width);
              this.chatHeight = Number(size.height);
            })
          if (this.chatReady() && this.offline && !this.offlineDismissed) {
            this.connectionBar()
          }
        }.width('100%').height('100%').padding({ bottom: this.chatReady() ? 0 : this.bottomInset() })
          .backgroundColor(this.frame().background)
      }.tabBar(this.tabStyle(0))
      TabContent() {
        if (!this.online || this.lowSpace) {
          this.statusPane()
        } else {
          WorkspacePane({
            folder: $folder, query: $query, details: $fileDetails, hint: this.fileHint,
            busy: this.busy, operation: this.operation, inset: this.bottomInset(),
            progress: this.progress, wide: this.wide, notify: (message: string) => this.toast(message),
            browse: (path: string, hidden: boolean) => this.listFiles(path, hidden),
            transfer: (name: string) => this.transfer(name), preview: (name: string) => this.preview(name)
          })
        }
      }.tabBar(this.tabStyle(1))
      TabContent() {
        if (!this.online || this.lowSpace) {
          this.statusPane()
        } else if (this.tab === 2) {
          TerminalPane({ sessions: this.sessions, terminalDrawer: $drawer, name: this.terminalName,
            unread: this.unread, inset: this.bottomInset(), notify: (s: string) => this.toast(s) })
        }
      }.tabBar(this.tabStyle(2))
      TabContent() {
        this.settingsPanel()
      }.tabBar(this.tabStyle(3))
    }.width('100%').height('100%').backgroundColor(this.frame().background)
      .scrollable(false).animationDuration(0).attributeModifier(this.showTabBar() ? this.bar : this.hiddenBar)
      .barHeight(this.showTabBar() && FLOATING_TABS ? TAB_HEIGHT : 0, true)
      .onChange((index: number) => { this.tab = index; })
      .onSizeChange((_old: SizeOptions, next: SizeOptions) => { this.wide = Number(next.width) >= 600; })
  }

  build() {
    Stack({ alignContent: Alignment.Bottom }) {
      Column().width('100%').height('100%').backgroundColor(this.frame().background)
        .expandSafeArea([SafeAreaType.SYSTEM], [SafeAreaEdge.TOP, SafeAreaEdge.BOTTOM])
        .hitTestBehavior(HitTestMode.None).accessibilityLevel('no')
      Column() {
        if (this.tab !== 0 && this.chatReady() && this.activity === '待审批') {
          Button('对话正在等待审批  ·  返回查看').height(40).width('100%')
            .borderRadius(0).fontSize(14).fontColor(this.p.warning).backgroundColor(this.p.surface)
            .onClick(() => { this.tab = 0; })
        }
        Stack() { this.mainView() }.width('100%').layoutWeight(1)
      }.width('100%').height('100%')
      if (this.tab === 0 && this.chatReady() && !this.keyboard && !this.browser && !this.suspending) {
        ChatNavigation({ activity: this.activity, tab: $tab, expanded: $navigationOpen, p: this.frame(), w: this.chatWidth, h: this.chatHeight })
      }
      if (!FLOATING_TABS && this.showTabBar()) {
        CompactNavigation({ activity: this.chatReady() ? this.activity : '', tab: $tab, p: this.frame() })
      }
      if (this.browser) {
        MiniBrowser({
          session: this.browser,
          dismiss: (session: BrowserSession) => this.dismissBrowser(session),
          external: (link: string) => this.openExternal(link)
        })
      }
      if (this.suspending) {
        Column({ space: 16 }) {
          Text('正在休眠 Linux').fontColor(this.p.foreground)
          this.action('取消休眠', () => this.cancelSleep())
        }.width('100%').height('100%').justifyContent(FlexAlign.Center)
          .backgroundColor(this.p.background).hitTestBehavior(HitTestMode.Block)
      }
    }.width('100%').height('100%')
  }
}
