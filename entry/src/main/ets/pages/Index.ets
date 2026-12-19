// SPDX-License-Identifier: GPL-2.0-only
import { WEB_ORIGIN, LOGIN_POPUP, isLoginLink, isExternalLink } from '../runtime/BrowserLinks';
import { startupSteps, startupStep } from '../runtime/Startup';
import { SleepRequest, resumeProbe } from '../runtime/LinuxSleep';
import { systemDateTime } from '@kit.BasicServicesKit';
import { common } from '@kit.AbilityKit';
import { KeyboardAvoidMode, SymbolGlyphModifier } from '@kit.ArkUI';
import { webview } from '@kit.ArkWeb';
import { picker } from '@kit.CoreFileKit';
import guest from 'libharmosail.so';
import { AppPalette, makePalette } from '../theme/Appearance';
import { BrokerEvent, TerminalSession, TerminalSessions, LinuxInfo } from '../input/TerminalSessions';
import { hasBundledDesktop, prepareBundledDesktop } from '../storage/DesktopStarter';
import { startSpaceNotice } from '../storage/StartSpace';
import { WorkspacePane } from '../components/WorkspacePane';
import { FilePreview, Folder, emptyFolder } from '../runtime/FileView';
import { Workspace } from '../runtime/Workspace';
import { SettingsPanel } from '../components/SettingsPanel';
import { CompactNavigation, DESTINATIONS, FLOATING_TABS, NavigationBar, TAB_HEIGHT, TAB_INSET } from '../components/NavigationBar';
import { TerminalPane } from '../components/TerminalPane';
import { savePrivacyConsent } from '../privacy/PrivacyPolicy';

PersistentStorage.persistProp<number>('dshMemory', 1536);
PersistentStorage.persistProp<number>('dshCpus', 0);
PersistentStorage.persistProp<number>('terminalFontSize', 14);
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
  @State phase: string = 'disk';
  @State detail: string = '';
  @State launch: string = '';
  @State webError: boolean = false;
  @State loadingPage: boolean = false;
  @State online: boolean = false;
  @State lowSpace: boolean = false;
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

  private reload(): void {
    try {
      this.webError = false;
      this.web.loadUrl(this.launch);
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
  }

  aboutToDisappear(): void {
    this.cancelSleep();
    this.ticket++;
    if (this.timer >= 0) clearInterval(this.timer);
    this.timer = -1;
  }

  onBackPress(): boolean {
    if (this.suspending) { this.cancelSleep(); return true; }
    if (this.drawer) { this.drawer = false; return true; }
    if (this.tab === 3 && this.trail.length > 1) { this.trail.pop(); return true; }
    if (this.tab === 1) {
      if (this.fileDetails) { this.fileDetails = false; return true; }
      if (this.query) { this.query = ''; return true; }
      if (this.history.length && this.online && !this.busy && !this.lowSpace) {
        const previous = this.history.pop();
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
    this.lowSpace = false;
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
    this.phase = event.phase ?? 'failed';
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
      case 'starting': return '正在启动 DeepSeek Harness';
      case 'stopping': return '正在停止服务';
      case 'stopped': return 'DSH 已停止';
      case 'failed': return this.online ? 'DSH 服务异常' : '环境启动失败';
      case 'missing': return '缺少 Linux 运行时';
      default: return '运行中';
    }
  }

  private openBrowser(link: string, userGesture: boolean): void {
    if (!isLoginLink(link) && !(userGesture && isExternalLink(link))) return;
    this.context().openLink(link, { appLinkingOnly: false }).catch(() => {
      this.toast('无法打开系统浏览器，请复制链接后在浏览器中打开');
    });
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
        if (!returning) {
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
        this.folder = emptyFolder(path, hidden);
        this.fileHint = (e as Error).message;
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
  statusPane() {
    Column({ space: 14 }) {
      Image($r('app.media.mark')).width(46).height(46).fillColor(this.p.accent)
      Text('DSH Linux').fontSize(26).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
      Text(this.title()).fontSize(16).fontColor(this.p.secondary)
      if (this.lowSpace || this.webError || this.phase === 'failed' || this.phase === 'stopped' || this.phase === 'missing') {
        Text(this.lowSpace ? 'Alpine Linux 已暂停。请释放手机空间后恢复。' :
          (this.webError ? '可以重新连接，也可以在设置的「DSH 服务」中重启服务。' : this.detail))
          .fontSize(14).lineHeight(22).textAlign(TextAlign.Center).fontColor(this.p.muted)
        if (this.phase !== 'missing') {
          this.action(this.phase === 'stopped' ? '启动 DSH' : (this.lowSpace ? '恢复' : '重试'), () => this.retry(), true)
        }
        if (this.online && !this.lowSpace) {
          this.action('打开终端', () => { this.tab = 2; })
        }
      } else {
        if (startupStep(this.phase, this.restartSample) >= 0) {
          Row({ space: 6 }) {
            ForEach(startupSteps(this.restartSample), (label: string, index: number) => {
              Column({ space: 10 }) {
                if (index === startupStep(this.phase, this.restartSample)) {
                  LoadingProgress().width(20).height(20).color(this.p.accent)
                } else if (index < startupStep(this.phase, this.restartSample)) {
                  SymbolGlyph($r('sys.symbol.checkmark_circle_fill')).fontSize(20).fontColor([this.p.accent])
                } else {
                  Stack() {
                    Rect().width(8).height(8).radius(4).fill(this.p.border)
                  }.width(20).height(20)
                }
                Text(label).fontSize(13).fontColor(index === startupStep(this.phase, this.restartSample) ?
                  this.p.accent : this.p.muted)
              }.layoutWeight(1)
            }, (label: string) => label)
          }.padding({ top: 18, bottom: 18, left: 8, right: 8 }).borderRadius(22).backgroundColor(this.p.surface)
            .width('100%').constraintSize({ maxWidth: this.restartSample ? 208 : 360 }).margin({ top: 12 })
          if (this.phase === 'disk' || this.phase === 'linux') {
            Text('首次启动或更新后，准备环境可能需要一些时间。')
              .fontSize(13).lineHeight(20).textAlign(TextAlign.Center).fontColor(this.p.muted)
          } else if (this.phase === 'starting') {
            Text('Linux 已就绪，可以先使用文件和终端。').fontSize(13).fontColor(this.p.muted)
          } else if (this.loadingPage) {
            Button('显示页面').fontSize(14).fontColor(this.p.accent).backgroundColor(Color.Transparent)
              .onClick(() => { this.loadingPage = false; })
          }
        } else {
          LoadingProgress().width(26).height(26).color(this.p.accent)
        }
      }
    }.width('100%').height('100%').padding(32).justifyContent(FlexAlign.Center).backgroundColor(this.p.background)
  }

  @Builder
  conversation() {
    if (this.launch) {
      Web({ src: this.launch, controller: this.web })
        .javaScriptAccess(true).domStorageAccess(true).fileAccess(false)
        .darkMode(WebDarkMode.Auto).forceDarkAccess(false).multiWindowAccess(true)
        .javaScriptOnDocumentStart([{ script: LOGIN_POPUP, scriptRules: [WEB_ORIGIN] }])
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
          if (e.request.isMainFrame() && e.request.getRequestUrl().startsWith(ORIGIN)) this.webError = true;
        })
        .onPageEnd((e) => {
          if (!e.url.startsWith(ORIGIN) || e.url.includes('token=')) return;
          this.loadingPage = false;
          if (!this.pageMs) {
            const end = elapsedMs();
            this.pageMs = end - this.milestone;
            this.totalMs = end - this.startedAt;
          }
        })
        .onRenderExited(() => { this.webError = true; })
        .width('100%').height('100%')
        .visibility(this.tab === 0 && !this.lowSpace && !this.webError ? Visibility.Visible : Visibility.Hidden)
    }
    if (this.tab === 0 && (!this.launch || this.loadingPage || this.webError || this.lowSpace)) {
      this.statusPane()
    }
  }

  @Builder
  settingsPanel() {
    SettingsPanel({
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

  private tabStyle(index: number): BottomTabBarStyle {
    const item = DESTINATIONS[index];
    const symbol: TabBarSymbol = {
      normal: new SymbolGlyphModifier(item.icon).fontColor([this.p.secondary]),
      selected: new SymbolGlyphModifier(item.selected).fontColor([this.p.accent])
    };
    return BottomTabBarStyle.of(symbol, item.title).labelStyle({
      selectedColor: this.p.accent, unselectedColor: this.p.secondary
    });
  }

  @Builder
  mainView() {
    Tabs({ barPosition: BarPosition.End, index: this.tab }) {
      TabContent() {
        Stack() { this.conversation() }
          .width('100%').height('100%').padding({ bottom: this.bottomInset() })
      }.tabBar(this.tabStyle(0))
      TabContent() {
        if (!this.online || this.lowSpace) {
          this.statusPane()
        } else {
          WorkspacePane({
            folder: $folder, query: $query, details: $fileDetails, hint: this.fileHint,
            busy: this.busy, operation: this.operation, inset: this.bottomInset(),
            progress: this.progress, wide: this.wide,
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
    }.width('100%').height('100%').backgroundColor(this.p.background)
      .scrollable(false).animationDuration(0).attributeModifier(this.keyboard ? this.hiddenBar : this.bar)
      .barHeight(this.keyboard || !FLOATING_TABS ? 0 : TAB_HEIGHT, true)
      .onChange((index: number) => { this.tab = index; })
      .onSizeChange((_old: SizeOptions, next: SizeOptions) => { this.wide = Number(next.width) >= 600; })
  }

  build() {
    Stack({ alignContent: Alignment.Bottom }) {
      Column().width('100%').height('100%').backgroundColor(this.p.background)
        .expandSafeArea([SafeAreaType.SYSTEM], [SafeAreaEdge.TOP, SafeAreaEdge.BOTTOM])
        .hitTestBehavior(HitTestMode.None).accessibilityLevel('no')
      this.mainView()
      if (!FLOATING_TABS && !this.keyboard) {
        CompactNavigation({ tab: $tab })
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
