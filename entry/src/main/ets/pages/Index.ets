// SPDX-License-Identifier: GPL-2.0-only
import { WEB_ORIGIN, LOGIN_POPUP, isLoginLink, isExternalLink } from '../runtime/BrowserLinks';
import { SleepRequest, resumeProbe } from '../runtime/LinuxSleep';
import { systemDateTime } from '@kit.BasicServicesKit';
import { util } from '@kit.ArkTS';
import { common } from '@kit.AbilityKit';
import { KeyboardAvoidMode } from '@kit.ArkUI';
import { webview } from '@kit.ArkWeb';
import { picker } from '@kit.CoreFileKit';
import guest, { TerminalRun } from 'libharmosail.so';
import { AppPalette, makePalette } from '../theme/Appearance';
import { BrokerEvent, TerminalSession, TerminalSessions, LinuxInfo } from '../input/TerminalSessions';
import { hasBundledDesktop, prepareBundledDesktop } from '../storage/DesktopStarter';
import { startSpaceNotice } from '../storage/StartSpace';
import { Workspace } from '../runtime/Workspace';
import { PrivacyContent } from '../components/PrivacyContent';
import { savePrivacyConsent } from '../privacy/PrivacyPolicy';

PersistentStorage.persistProp<number>('dshMemory', 1536);
PersistentStorage.persistProp<number>('dshCpus', 0);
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
  @StorageLink('linuxBackgroundNotice') notice: string = '切到后台后，任务可能被系统暂停。';
  @StorageLink('linuxResumedAt') @Watch('verifyWake') resumedAt: number = 0;
  @State suspending: boolean = false;
  @State resumeNote: string = '';
  private sleepRequest: SleepRequest = new SleepRequest();
  @State tab: number = 0;
  @State phase: string = 'disk';
  @State detail: string = '';
  @State launch: string = '';
  @State webError: boolean = false;
  @State online: boolean = false;
  @State lowSpace: boolean = false;
  @State info: LinuxInfo | undefined = undefined;
  @State files: string[] = [];
  @State fileHint: string = '';
  @State busy: boolean = false;
  @State progress: number = -1;
  @State output: string = '';
  @State input: string = '';
  @State ended: boolean = false;
  @State shellIds: string[] = [];
  @State selectedShell: string = '';
  @State unreadShells: string[] = [];
  @State notices: string[] = [];
  @State sheet: string = '';
  @State license: string = '';
  private web: webview.WebviewController = new webview.WebviewController();
  private scroll: Scroller = new Scroller();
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
      title: '关闭终端 ' + id + '？',
      message: busy ? '此终端仍有进程在运行。关闭可能中断任务。' : '尚未执行的输入会丢失。',
      primaryButton: { value: '保留', action: () => {} },
      secondaryButton: { value: '关闭', action: () => channel.close(id) }
    });
  }

  private draft(text: string): void {
    this.input = text;
    const active = this.sessions.active();
    if (active) active.draft = text;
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
    if (this.sheet) { this.sheet = ''; return true; }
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
    this.output = '';
    this.input = '';
    this.shellIds = [];
    this.selectedShell = '';
    this.unreadShells = [];
    this.ended = false;
    this.info = undefined;
    this.files = [];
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
    this.online = false;
    this.lowSpace = false;
    this.launch = '';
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
    const items = this.sessions.sessions;
    const ids = items.map((s: TerminalSession) => s.id);
    const unread = items.filter((s: TerminalSession) => s.unread).map((s: TerminalSession) => s.id);
    if (this.shellIds.join() !== ids.join()) this.shellIds = ids;
    if (this.unreadShells.join() !== unread.join()) this.unreadShells = unread;
    const active = this.sessions.active();
    if (!active) {
      this.selectedShell = '';
      this.output = '';
      this.ended = true;
      return;
    }
    const switched = this.selectedShell !== active.id;
    if (switched) {
      this.input = active.draft;
      this.selectedShell = active.id;
    }
    this.ended = active.exited;
    if (this.tab !== 2) return;
    const next = active.line.history.map((run: TerminalRun) => run.text).join('') +
      (active.line.hasHistory ? '\n' : '') + active.line.line.map((run: TerminalRun) => run.text).join('');
    if (switched || next !== this.output) {
      setTimeout((): void => { if (this.tab === 2) this.scroll.scrollEdge(Edge.Bottom); }, 30);
    }
    this.output = next;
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
      case 'disk': return '正在准备工作区';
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

  private async listFiles(): Promise<void> {
    if (!this.online || this.busy) return;
    this.busy = true;
    try {
      const res = await this.sessions.exchange({ id: 'dsh', op: 'list' });
      this.files = res.files ?? [];
      this.fileHint = res.more ? '仅显示前 200 个文件' : '';
    } catch (e) {
      this.fileHint = (e as Error).message;
    } finally { this.busy = false; }
  }

  private async transfer(name: string = ''): Promise<void> {
    if (!this.online || this.busy) return;
    const space = new Workspace(this.sessions, this.context());
    const update = (value: number): void => { this.progress = value; };
    this.busy = true;
    try {
      if (name) {
        if (await space.download(name, update)) this.toast('文件已导出');
      } else {
        const saved = await space.upload(update);
        if (saved) this.toast('已导入 ' + saved);
      }
    } catch (e) {
      this.sessions.service('cancel');
      this.toast((e as Error).message || '传输未完成，请检查目标文件');
    } finally {
      this.progress = -1;
      this.busy = false;
      this.listFiles();
    }
  }

  private select(tab: number): void {
    this.tab = tab;
    if (tab === 1) this.listFiles();
    if (tab === 2) {
      this.sessions.ensureShell();
      this.terminalChanged();
    }
    if (tab === 3) this.sessions.requestSystemInfo();
  }

  private submit(): void {
    if (this.sessions.send(this.input + '\r')) this.draft('');
    else this.toast('终端还未就绪，或输入内容过长');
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

  private showLicense(name: string, path: string): void {
    const data = this.context().resourceManager.getRawFileContentSync(path);
    this.license = util.TextDecoder.create('UTF-8').decodeToString(data);
    this.sheet = name;
  }

  @Builder
  action(label: string, run: () => void, primary: boolean = false, enabled: boolean = true) {
    Button(label).fontSize(14).height(38).padding({ left: 16, right: 16 })
      .fontColor(primary ? this.p.onAccent : this.p.foreground)
      .backgroundColor(primary ? this.p.accent : this.p.raised)
      .enabled(enabled).onClick(run)
  }

  @Builder
  note(label: string) {
    Text(label).fontSize(13).lineHeight(20).fontColor(this.p.muted).width('100%').copyOption(CopyOptions.LocalDevice)
  }

  @Builder
  heading(label: string) {
    Text(label).fontSize(24).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
  }

  @Builder
  statusPane() {
    Column({ space: 14 }) {
      Image($r('app.media.mark')).width(46).height(46).fillColor(this.p.accent)
      Text('DSH Linux').fontSize(26).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
      Text(this.title()).fontSize(16).fontColor(this.p.secondary)
      if (this.lowSpace || this.webError || this.phase === 'failed' || this.phase === 'stopped' || this.phase === 'missing') {
        Text(this.lowSpace ? 'Alpine Linux 已暂停。请释放手机空间后恢复。' :
          (this.webError ? '可以重新连接，也可以在运行设置中重启服务。' : this.detail))
          .fontSize(14).lineHeight(22).textAlign(TextAlign.Center).fontColor(this.p.muted)
        if (this.phase !== 'missing') {
          this.action(this.phase === 'stopped' ? '启动 DSH' : (this.lowSpace ? '恢复' : '重试'), () => this.retry(), true)
        }
        if (this.online && !this.lowSpace) {
          this.action('打开终端', () => this.select(2))
        }
      } else {
        LoadingProgress().width(26).height(26).color(this.p.accent)
        if (this.phase === 'disk') {
          Text('首次启动需要解压并校验系统镜像').fontSize(13).fontColor(this.p.muted)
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
          if (!this.pageMs && e.url.startsWith(ORIGIN) && !e.url.includes('token=')) {
            const end = elapsedMs();
            this.pageMs = end - this.milestone;
            this.totalMs = end - this.startedAt;
          }
        })
        .onRenderExited(() => { this.webError = true; })
        .width('100%').height('100%')
        .visibility(this.tab === 0 && !this.lowSpace && !this.webError ? Visibility.Visible : Visibility.Hidden)
    }
    if (this.tab === 0 && (!this.launch || this.webError || this.lowSpace)) {
      this.statusPane()
    }
  }

  @Builder
  workspacePane() {
    Column({ space: 14 }) {
      Row({ space: 8 }) {
        this.heading('工作区文件')
        Blank()
        this.action('刷新', () => this.listFiles(), false, !this.busy)
      }.width('100%')
      this.note('DSH 默认工作区  ·  仅显示顶层文件，单个文件最大 32 MiB。其他项目请将结果放入 ~/Documents/deepseek-harness/default-workspace。')
      if (this.fileHint) { this.note(this.fileHint) }
      if (this.progress >= 0) {
        Progress({ value: this.progress, total: 100 }).width('100%').color(this.p.accent)
      }
      if (this.files.length === 0) {
        Column({ space: 12 }) {
          Image($r('app.media.files')).width(36).height(36).fillColor(this.p.muted)
          Text(this.busy ? '正在读取…' : '工作区还没有文件').fontColor(this.p.secondary)
        }.layoutWeight(1).justifyContent(FlexAlign.Center)
      } else {
        List() {
          ForEach(this.files, (file: string) => {
            ListItem() {
              Row({ space: 10 }) {
                Image($r('app.media.doc')).width(22).height(22).fillColor(this.p.muted)
                Text(file).fontSize(15).fontColor(this.p.foreground).maxLines(2)
                  .textOverflow({ overflow: TextOverflow.Ellipsis }).layoutWeight(1).copyOption(CopyOptions.LocalDevice)
                this.action('导出', () => this.transfer(file), false, !this.busy)
              }.width('100%').padding({ top: 12, bottom: 12 })
            }
          }, (file: string) => file)
        }.layoutWeight(1).divider({ strokeWidth: 0.5, color: this.p.border })
      }
      Button('从手机导入').width('100%').height(46).fontColor(this.p.onAccent)
        .backgroundColor(this.p.accent).enabled(!this.busy).onClick(() => this.transfer())
    }.width('100%').height('100%').padding(20).backgroundColor(this.p.background)
  }

  @Builder
  terminalPane() {
    Column({ space: 12 }) {
      Row({ space: 8 }) {
        this.heading('终端')
        Blank()
        this.action('新建', () => this.sessions.create(), false, this.shellIds.length < 8)
        if (this.selectedShell) {
          this.action('关闭', () => this.sessions.checkClose(this.selectedShell))
        }
      }.width('100%')
      if (this.shellIds.length > 1) {
        Scroll() {
          Row({ space: 8 }) {
            ForEach(this.shellIds, (id: string) => {
              Text('终端 ' + id + (this.unreadShells.includes(id) ? ' •' : ''))
                .fontSize(14).fontColor(this.selectedShell === id ? this.p.accent : this.p.secondary)
                .padding({ left: 12, right: 12, top: 9, bottom: 9 }).borderRadius(10)
                .backgroundColor(this.selectedShell === id ? this.p.selected : this.p.surface)
                .accessibilitySelected(this.selectedShell === id).onClick(() => this.sessions.select(id))
            }, (id: string) => id)
          }
        }.scrollable(ScrollDirection.Horizontal).scrollBar(BarState.Off).width('100%')
      }
      Scroll(this.scroll) {
        Text(this.output).fontFamily('monospace').fontSize(13).lineHeight(19).width('100%')
          .fontColor(this.p.foreground).copyOption(CopyOptions.LocalDevice)
      }.layoutWeight(1).align(Alignment.TopStart).width('100%')
      if (this.ended) {
        this.action('重新打开终端', () => {
          this.sessions.close(this.sessions.activeId);
          this.sessions.create();
        })
      } else {
        Row({ space: 8 }) {
          this.action('Ctrl C', () => { this.sessions.send('\x03'); })
          this.action('Tab', () => {
            if (this.sessions.send(this.input + '\t')) this.draft('');
          })
          this.action('↑', () => { this.sessions.send('\x1b[A'); })
          this.action('↓', () => { this.sessions.send('\x1b[B'); })
        }.width('100%')
        Row({ space: 8 }) {
          TextInput({ text: this.input, placeholder: '输入命令' }).layoutWeight(1).fontSize(15)
            .fontColor(this.p.foreground).backgroundColor(this.p.surface).enterKeyType(EnterKeyType.Send)
            .onChange((v: string) => this.draft(v)).onSubmit(() => this.submit())
          this.action('执行', () => this.submit(), true)
        }
      }
    }.width('100%').height('100%').padding(16).backgroundColor(this.p.background)
  }

  @Builder
  item(label: string, value: string) {
    Row({ space: 12 }) {
      Text(label).fontColor(this.p.secondary).fontSize(14)
      Text(value).fontColor(this.p.foreground).fontSize(14).layoutWeight(1).textAlign(TextAlign.End)
    }.width('100%').padding({ top: 5, bottom: 5 })
  }

  @Builder
  options() {
    Scroll() {
      Column({ space: 14 }) {
        Row() {
          this.heading('运行设置')
          Blank()
          if (this.online) {
            this.action('刷新', () => this.sessions.requestSystemInfo())
          }
        }.width('100%')
        Column({ space: 10 }) {
          this.item('DeepSeek Harness', this.title())
          if (this.online) {
            Row({ space: 10 }) {
              if (this.phase === 'ready' || this.phase === 'starting') {
                this.action('重启服务', () => this.confirm(true))
                this.action('停止服务', () => this.confirm(false))
              } else if (this.phase !== 'stopping') {
                this.action('启动服务', () => this.retry(), true)
              }
            }.width('100%')
          }
          if (this.launch && !this.lowSpace) {
            Row({ space: 8 }) {
              this.action('重新连接页面', () => this.reload())
              this.action('休眠 Linux', () => this.confirmSleep(), false, !this.busy && !this.webError)
            }.width('100%')
          }
          if (this.info) {
            Divider().color(this.p.border)
            this.item('系统', this.info.distribution + ' · ' + this.info.architecture)
            this.item('CPU', String(this.info.cpus) + ' 核')
            this.item('内存', Math.round(this.info.memoryUsedBytes / 1048576) + ' / ' +
              Math.round(this.info.memoryBytes / 1048576) + ' MiB')
            this.item('可用磁盘', (this.info.freeBytes / 1073741824).toFixed(2) + ' GiB')
          }
        }.backgroundColor(this.p.surface).padding(16).borderRadius(16).width('100%')
        if (this.online) {
          this.note((this.restartSample ? '重启服务' :
            '镜像准备 ' + this.diskMs + ' ms · Linux ' + this.linuxMs + ' ms') +
            (this.serviceMs ? ' · DSH ' + this.serviceMs + ' ms' : '') +
            (this.pageMs ? ' · 页面加载 ' + this.pageMs + ' ms' : '') +
            (this.totalMs ? ' · 合计 ' + this.totalMs + ' ms' : ''))
        }
        if (this.resumeNote) { this.note(this.resumeNote) }
        this.note(this.notice)
        Text('下次启动 Alpine Linux 时生效').fontColor(this.p.foreground).fontWeight(FontWeight.Medium).fontSize(16)
        Row({ space: 6 }) {
          ForEach([0, 1, 2], (n: number) => {
            this.action(n === 0 ? '自动' : n + ' 核', () => { this.cpus = n; }, this.cpus === n)
          })
        }
        Row({ space: 6 }) {
          ForEach([1024, 1536, 2048], (n: number) => {
            this.action((n / 1024) + ' GiB', () => { this.memory = n; }, this.memory === n)
          })
        }
        Divider().color(this.p.border)
        this.note('DSH Linux 0.2.0  ·  基于 HarmoSail 和 DeepSeek Harness 的第三方客户端。模型、密钥和工具权限在对话页的官方设置中管理。')
        Row({ space: 8 }) {
          this.action('隐私说明', () => { this.sheet = '隐私说明'; })
          this.action('开源许可', () => { this.sheet = '开源许可'; })
        }
      }.alignItems(HorizontalAlign.Start).padding(20).width('100%').constraintSize({ maxWidth: 680 })
    }.width('100%').height('100%').backgroundColor(this.p.background)
  }

  @Builder
  information() {
    Column({ space: 14 }) {
      Row() {
        this.action('返回', () => { this.sheet = ''; })
        Blank()
        Text(this.sheet).fontSize(16).fontWeight(FontWeight.Medium).fontColor(this.p.foreground)
      }.width('100%')
      if (this.sheet === '隐私说明') {
        Scroll() { PrivacyContent() }.layoutWeight(1)
        this.action('撤回同意并退出', () => {
          this.getUIContext().showAlertDialog({ title: '撤回同意并退出？', message: '运行中的任务会中断，已保存的数据不会被删除。',
            primaryButton: { value: '取消', action: () => {} },
            secondaryButton: { value: '退出', action: () => this.revoke() } });
        })
      } else if (this.sheet === '开源许可') {
        this.action('DeepSeek Harness', () => this.showLicense('DeepSeek Harness', 'dsh-LICENSE.txt'))
        this.action('HarmoSail / DSH Linux', () => this.showLicense('GPL 2.0', 'GPL-2.0.txt'))
        this.action('libvterm', () => this.showLicense('libvterm', 'libvterm-LICENSE.txt'))
        this.action('Zstandard', () => this.showLicense('Zstandard', 'zstd-LICENSE.txt'))
        if (this.notices.length) {
          List({ space: 8 }) {
            ForEach(this.notices, (name: string) => {
              ListItem() {
                this.action(name, () => this.showLicense('运行库许可', 'native-licenses/' + name))
              }
            })
          }.layoutWeight(1).width('100%')
        }
      } else {
        Scroll() { this.note(this.license) }.layoutWeight(1)
      }
    }.padding(20).width('100%').height('100%').backgroundColor(this.p.background)
  }

  @Builder
  nav(id: number, label: string, icon: Resource) {
    Column({ space: 3 }) {
      Image(icon).width(21).height(21).fillColor(this.tab === id ? this.p.accent : this.p.muted)
      Text(label).fontSize(11).fontWeight(this.tab === id ? FontWeight.Medium : FontWeight.Regular)
        .fontColor(this.tab === id ? this.p.accent : this.p.muted)
    }.layoutWeight(1).height(56).justifyContent(FlexAlign.Center).onClick(() => this.select(id))
      .accessibilityGroup(true).accessibilityText(label).accessibilitySelected(this.tab === id)
  }

  build() {
    Column() {
      Stack() {
        this.conversation()
        if ((this.tab === 1 || this.tab === 2) && (!this.online || this.lowSpace)) {
          this.statusPane()
        } else if (this.tab === 1) {
          this.workspacePane()
        } else if (this.tab === 2) {
          this.terminalPane()
        } else if (this.tab === 3) {
          this.options()
        }
        if (this.sheet) { this.information() }
        if (this.suspending) {
          Column({ space: 16 }) {
            Text('正在休眠 Linux').fontColor(this.p.foreground)
            this.action('取消休眠', () => this.cancelSleep())
          }.width('100%').height('100%').justifyContent(FlexAlign.Center)
            .backgroundColor(this.p.background).hitTestBehavior(HitTestMode.Block)
        }
      }.width('100%').layoutWeight(1)
      if (!this.sheet && !this.suspending) {
        Divider().color(this.p.border).strokeWidth(0.5)
        Row() {
          this.nav(0, '对话', $r('app.media.chat'))
          this.nav(1, '文件', $r('app.media.files'))
          this.nav(2, '终端', $r('app.media.console'))
          this.nav(3, '运行', $r('app.media.options'))
        }.height(56).width('100%').constraintSize({ maxWidth: 620 })
      }
    }.width('100%').height('100%').backgroundColor(this.p.background)
  }
}
