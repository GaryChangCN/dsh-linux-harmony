// SPDX-License-Identifier: GPL-2.0-only
import { bundleManager, common } from '@kit.AbilityKit';
import { util } from '@kit.ArkTS';
import { LinuxInfo } from '../input/TerminalSessions';
import { AppPalette, makePalette } from '../theme/Appearance';
import { AppearanceSettings } from './AppearanceSettings';
import { PortSettings } from './PortSettings';
import { PortRule } from '../runtime/Ports';
import { openHarmoSail } from '../runtime/ExternalApps';
import { PrivacyContent } from './PrivacyContent';

@Component
export struct SettingsPanel {
  @StorageLink('appPalette') p: AppPalette = makePalette('blue', true);
  @StorageLink('appearanceMode') mode: string = 'system';
  @StorageLink('terminalFontSize') terminalSize: number = 14;
  @StorageLink('dshMemory') memory: number = 1536;
  @StorageLink('dshCpus') cpus: number = 0;
  @StorageLink('linuxBackgroundNotice') notice: string = '切到后台后，任务可能被系统暂停。';
  @Link @Watch('resetScroll') trail: string[];
  @StorageLink('systemBrowser') systemBrowser: boolean = false;
  openPreview: (link: string) => void = () => {};
  @Prop ports: PortRule[];
  updatePorts: (host: number, guest: number) => string = () => '';
  @Prop status: string;
  @Prop healthy: boolean;
  @Prop online: boolean;
  @Prop phase: string;
  @Prop canSleep: boolean;
  @Prop canReload: boolean;
  @Prop info: LinuxInfo | undefined;
  @Prop resumeNote: string;
  @Prop restartSample: boolean;
  @Prop diskMs: number;
  @Prop linuxMs: number;
  @Prop serviceMs: number;
  @Prop pageMs: number;
  @Prop totalMs: number;
  @Prop notices: string[];
  @Prop inset: number;
  reload: () => void = () => {};
  retry: () => void = () => {};
  confirm: (restart: boolean) => void = () => {};
  sleep: () => void = () => {};
  refresh: () => void = () => {};
  revoke: () => void = () => {};
  @State private license: string = '';
  private home: Scroller = new Scroller();
  private detail: Scroller = new Scroller();
  private homeY: number = 0;

  @State private version: string = '';

  aboutToAppear(): void {
    bundleManager.getBundleInfoForSelf(bundleManager.BundleFlag.GET_BUNDLE_INFO_DEFAULT)
      .then((info: bundleManager.BundleInfo) => { this.version = info.versionName; })
      .catch(() => { this.version = '—'; });
  }

  private resetScroll(): void {
    if (this.trail.length > 1) this.detail.scrollEdge(Edge.Top);
  }

  private current(): string {
    return this.trail[this.trail.length - 1];
  }

  private open(title: string): void {
    if (this.trail.length === 1) this.homeY = this.home.currentOffset().yOffset;
    this.trail.push(title);
  }

  private showLicense(title: string, path: string): void {
    try {
      const data = this.getUIContext().getHostContext()!.resourceManager.getRawFileContentSync(path);
      this.license = util.TextDecoder.create('UTF-8').decodeToString(data);
      this.open(title);
    } catch (_) {
      this.license = '无法读取许可文件';
      this.open(title);
    }
  }

  @Builder
  section(label: string) {
    Text(label).fontSize(15).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
      .margin({ top: 10, bottom: 2 })
  }

  @Builder
  note(value: string) {
    Text(value).fontSize(14).lineHeight(22).fontColor(this.p.secondary).width('100%').copyOption(CopyOptions.LocalDevice)
  }

  @Builder
  row(label: string, description: string, path: string = '') {
    Button({ type: ButtonType.Normal }) {
      Row({ space: 12 }) {
        Column({ space: 4 }) {
          Text(label).fontSize(16).fontWeight(FontWeight.Medium).fontColor(this.p.foreground).width('100%')
          if (description) {
            Text(description).fontSize(12).fontColor(this.p.muted).width('100%')
          }
        }.layoutWeight(1)
        SymbolGlyph($r('sys.symbol.chevron_right')).fontSize(24).width(24).height(24).fontColor([this.p.muted]).accessibilityLevel('no')
      }.width('100%').padding({ left: 16, right: 16, top: 10, bottom: 10 })
    }.width('100%').padding(0).borderRadius(12).backgroundColor(this.p.raised)
      .onClick(() => {
        if (path) this.showLicense(label, path);
        else this.open(label);
      })
  }

  @Builder
  action(label: string, run: () => void, enabled: () => boolean = () => true, warning: boolean = false) {
    Button(label, { type: ButtonType.Normal }).width('100%').height(46).fontSize(15).borderRadius(12)
      .fontColor(warning ? this.p.warning : this.p.accent).backgroundColor(this.p.raised)
      .enabled(enabled()).onClick(run)
  }

  // Evaluate changing values inside the builder so ArkUI observes late
  // version, timing and guest information updates on an already open tab.
  @Builder
  item(label: string, value: () => string) {
    Row({ space: 12 }) {
      Text(label).fontColor(this.p.secondary).fontSize(14)
      Text(value()).fontColor(this.p.foreground).fontSize(14).layoutWeight(1).textAlign(TextAlign.End)
        .copyOption(CopyOptions.LocalDevice)
    }.width('100%').padding({ top: 5, bottom: 5 })
  }

  @Builder
  preference(label: string, icon: Resource, color: string, value: () => string = () => '', service: boolean = false) {
    Button({ type: ButtonType.Normal }) {
      Row({ space: 9 }) {
        Stack() {
          SymbolGlyph(icon).fontSize(19).fontColor([Color.White])
        }.width(32).height(32).backgroundColor(service && this.healthy ? '#14996D' : color).borderRadius(16).accessibilityLevel('no')
        Text(label).fontSize(16).fontColor(this.p.foreground).layoutWeight(1).minFontSize(14).maxFontSize(16).maxLines(1)
        if (value()) {
          Text(value()).fontSize(13).fontColor(this.p.muted).maxLines(service ? 2 : 1)
            .constraintSize({ maxWidth: service ? '47%' : '40%' })
            .textOverflow({ overflow: TextOverflow.Ellipsis })
        }
        SymbolGlyph($r('sys.symbol.chevron_right')).fontSize(24).width(24).height(24).fontColor([this.p.muted]).accessibilityLevel('no')
      }.width('100%').padding({ left: 16, right: 16, top: 10, bottom: 10 })
    }.width('100%').padding(0).borderRadius(0).backgroundColor(this.p.surface).onClick(() => this.open(label))
  }

  @Builder
  separator() {
    Divider().color(this.p.border).strokeWidth(0.5).margin({ left: 57, right: 16 })
  }

  @Builder
  usage(name: string, used: () => number, total: () => number) {
    Column({ space: 6 }) {
      Row() {
        Text(name).fontColor(this.p.secondary).fontSize(13)
        Blank()
        Text(total() > 0 ? Math.round(100 * used() / total()) + '%' : '—')
          .fontSize(13).fontColor(this.p.foreground)
      }.width('100%')
      Progress({ value: used(), total: Math.max(1, total()) }).width('100%')
        .color(this.p.accent).backgroundColor(this.p.border)
    }.layoutWeight(1)
  }

  @Builder
  overview() {
    Column() {
      this.preference('DSH 服务', $r('sys.symbol.square_stack_3d_fill'), '#5B79A1',
        () => this.status, true)
      this.separator()
      this.preference('端口映射', $r('sys.symbol.arrow_left_arrow_right'), '#15877D',
        () => this.online ? this.ports.length + ' 个端口' : '')
      this.separator()
      this.preference('后台与休眠', $r('sys.symbol.moon_fill'), '#7562DB')
    }.width('100%').backgroundColor(this.p.surface).borderRadius(18).clip(true)
    Column() {
      this.preference('外观', $r('sys.symbol.paintpalette_fill'), '#E85771',
        () => this.mode === 'system' ? '跟随系统' : (this.mode === 'dark' ? '深色' : '浅色'))
      this.separator()
      this.preference('浏览器', $r('sys.symbol.link'), '#2876EF',
        () => this.systemBrowser ? '系统浏览器' : '内置浏览器')
      this.separator()
      Row({ space: 6 }) {
        Text('终端字号').fontSize(15).fontColor(this.p.foreground).layoutWeight(1)
        ForEach([12, 14, 16, 18], (size: number) => {
          Button(size.toString()).width(40).height(40).padding(0).fontSize(size)
            .backgroundColor(this.terminalSize === size ? this.p.selected : Color.Transparent)
            .fontColor(this.terminalSize === size ? this.p.selectedText : this.p.secondary)
            .accessibilityText('终端字号 ' + size).accessibilitySelected(this.terminalSize === size)
            .onClick(() => { this.terminalSize = size; })
        })
      }.width('100%').padding({ left: 16, right: 12, top: 6, bottom: 6 })
    }.width('100%').backgroundColor(this.p.surface).borderRadius(18).clip(true)
    Column() {
      this.preference('性能与资源', $r('sys.symbol.gearshape_fill'), '#2876EF',
        () => this.info && this.online ? this.info.cpus + ' 核' : '')
      if (this.online && this.info) {
        Row({ space: 18 }) {
          this.usage('内存', () => this.info!.memoryUsedBytes, () => this.info!.memoryBytes)
          this.usage('磁盘', () => this.info!.usedBytes, () => this.info!.totalBytes)
        }.width('100%').padding({ left: 16, right: 16, bottom: 14 })
          .onClick(() => this.open('性能与资源'))
      }
      this.separator()
      this.preference('启动耗时', $r('sys.symbol.timer'), '#ED821D', () => this.totalMs ? (this.totalMs / 1000).toFixed(1) + ' 秒' : '')
    }.width('100%').backgroundColor(this.p.surface).borderRadius(18).clip(true)
    Column() {
      this.preference('关于 DSH Linux', $r('sys.symbol.info_circle'), '#2876EF', () => this.version)
    }.width('100%').borderRadius(18).clip(true)
  }

  @Builder
  choices(values: number[], cpu: boolean) {
    Row({ space: 8 }) {
      ForEach(values, (n: number) => {
        Button(cpu ? (n === 0 ? '自动' : n + ' 核') : n / 1024 + ' GiB', { type: ButtonType.Normal })
          .height(42).layoutWeight(1).borderRadius(10).fontSize(14)
          .backgroundColor((cpu ? this.cpus : this.memory) === n ? this.p.selected : this.p.raised)
          .fontColor((cpu ? this.cpus : this.memory) === n ? this.p.selectedText : this.p.secondary)
          .accessibilitySelected((cpu ? this.cpus : this.memory) === n)
          .onClick(() => {
            if (cpu) this.cpus = n;
            else this.memory = n;
          })
      })
    }.width('100%')
  }

  @Builder
  resources() {
    if (this.info && this.online) {
      Column({ space: 6 }) {
        this.item('系统', () => this.info!.distribution + ' · ' + this.info!.architecture)
        this.item('内核', () => this.info!.kernel)
        this.item('CPU', () => this.info!.cpus + ' 核')
        this.item('已用内存', () => Math.round(this.info!.memoryUsedBytes / 1048576) + ' / ' +
          Math.round(this.info!.memoryBytes / 1048576) + ' MiB')
        Progress({ value: this.info.memoryUsedBytes, total: this.info.memoryBytes })
          .width('100%').color(this.p.accent).backgroundColor(this.p.border)
        this.item('已用磁盘', () => (this.info!.usedBytes / 1073741824).toFixed(2) + ' / ' +
          (this.info!.totalBytes / 1073741824).toFixed(2) + ' GiB')
        Progress({ value: this.info.usedBytes, total: this.info.totalBytes })
          .width('100%').color(this.p.accent).backgroundColor(this.p.border)
        this.item('可用磁盘', () => (this.info!.freeBytes / 1073741824).toFixed(2) + ' GiB')
      }.padding(16).borderRadius(20).backgroundColor(this.p.raised)
    } else {
      this.note(this.online ? '正在读取系统信息…' : 'Linux 就绪后可查看当前用量。')
    }
    this.section('CPU 核数')
    this.choices([0, 1, 2], true)
    this.section('内存上限')
    this.choices([1024, 1536, 2048], false)
    this.note('下次启动 Alpine Linux 时生效。休眠后唤醒或仅重启 DSH 不会更改资源配置。')
  }

  @Builder
  details() {
    if (this.current() === '外观') {
      AppearanceSettings()
    } else if (this.current() === '浏览器') {
      this.section('网页和开发预览')
      Row({ space: 8 }) {
        ForEach(['内置浏览器', '系统浏览器'], (title: string, index: number) => {
          Button(title, { type: ButtonType.Normal }).height(44).layoutWeight(1).borderRadius(12).fontSize(15)
            .backgroundColor(this.systemBrowser === (index === 1) ? this.p.selected : this.p.raised)
            .fontColor(this.systemBrowser === (index === 1) ? this.p.selectedText : this.p.secondary)
            .accessibilitySelected(this.systemBrowser === (index === 1))
            .onClick(() => { this.systemBrowser = index === 1; })
        })
      }.width('100%')
      this.note('内置浏览器可在应用内预览网页，也可以随时将普通网页转到系统浏览器。')
      this.section('DeepSeek 登录')
      this.note('登录始终使用内置浏览器，让 DSH 保持前台运行并接收授权回调。')
    } else if (this.current() === '性能与资源') {
      this.resources()
    } else if (this.current() === '启动耗时') {
      this.section(this.restartSample ? '最近一次重启服务' : '本次启动')
      if (!this.restartSample) {
        this.item('镜像准备', () => this.diskMs ? this.diskMs + ' ms' : '—')
        this.item('Linux', () => this.linuxMs ? this.linuxMs + ' ms' : '—')
      }
      this.item('DSH', () => this.serviceMs ? this.serviceMs + ' ms' : '—')
      this.item('页面加载', () => this.pageMs ? this.pageMs + ' ms' : '—')
      Divider().color(this.p.border)
      this.item('合计', () => this.totalMs ? this.totalMs + ' ms' : '—')
      if (this.resumeNote) { this.note(this.resumeNote) }
    } else if (this.current() === 'DSH 服务') {
      this.item('DeepSeek Harness', () => this.status)
      if (this.canReload) { this.action('重新连接页面', this.reload) }
      if (this.online) {
        if (this.phase === 'ready' || this.phase === 'starting') {
          this.action('重启服务', () => this.confirm(true))
          this.action('停止服务', () => this.confirm(false), () => true, true)
          this.note('重启或停止服务会中断当前对话任务，独立终端会继续运行。')
        } else if (this.phase !== 'stopping') {
          this.action('启动服务', this.retry)
        }
      }
      this.note('在对话页的官方设置中管理模型、密钥和工具权限。')
    } else if (this.current() === '端口映射') {
      PortSettings({ openPreview: this.openPreview, ports: this.ports, updatePorts: this.updatePorts, online: this.online, ready: this.phase === 'ready' })
    } else if (this.current() === '后台与休眠') {
      this.note(this.notice)
      this.note('暂停对话与终端任务并返回桌面。重新打开时会尝试从内存恢复，系统回收进程后需要冷启动。')
      this.action('休眠 Linux', this.sleep, () => this.canSleep)
      if (!this.canSleep) { this.note('请等待服务和页面可用，并完成文件传输。') }
      if (this.resumeNote) { this.note(this.resumeNote) }
    } else if (this.current() === '关于 DSH Linux') {
      this.item('DSH Linux', () => this.version)
      this.note('基于 DeepSeek Harness 的第三方客户端，Linux 运行环境由鸿舟提供。')
      Column({ space: 10 }) {
        Text('鸿舟 HarmoSail').fontSize(18).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
        this.note('想在鸿蒙上使用完整的 Linux 桌面？鸿舟内置 Debian 13，支持多会话终端、SSH 和图形应用。')
        Button('前往华为应用市场下载鸿舟').width('100%').height(44).fontSize(15)
          .backgroundColor(this.p.accent).fontColor(this.p.onAccent)
          .onClick(() => {
            openHarmoSail(this.getUIContext().getHostContext() as common.UIAbilityContext).catch(() => {
              this.getUIContext().getPromptAction().showToast({ message: '请在华为应用市场搜索「鸿舟」' });
            });
          })
      }.width('100%').alignItems(HorizontalAlign.Start).padding(16).backgroundColor(this.p.surface).borderRadius(18)
      this.row('隐私说明', '可撤回同意')
      this.row('开源许可', '')
    } else if (this.current() === '隐私说明') {
      PrivacyContent()
      this.action('撤回同意并退出', () => {
        this.getUIContext().showAlertDialog({ title: '撤回同意并退出？', message: '运行中的任务会中断，已保存的数据不会被删除。',
          primaryButton: { value: '取消', action: () => {} },
          secondaryButton: { value: '退出', action: this.revoke } });
      }, () => true, true)
    } else if (this.current() === '开源许可') {
      this.row('DeepSeek Harness', '', 'dsh-LICENSE.txt')
      this.row('HarmoSail / DSH Linux', '', 'GPL-2.0.txt')
      this.row('libvterm', '', 'libvterm-LICENSE.txt')
      this.row('Zstandard', '', 'zstd-LICENSE.txt')
      ForEach(this.notices, (name: string) => {
        this.row(name, '', 'native-licenses/' + name)
      })
    } else {
      this.note(this.license)
    }
  }

  build() {
    Column() {
      if (this.trail.length > 1) {
        Row({ space: 8 }) {
          Button({ type: ButtonType.Circle }) {
            SymbolGlyph($r('sys.symbol.chevron_left')).fontSize(20).fontColor([this.p.secondary])
          }.width(40).height(40).padding(0).backgroundColor(Color.Transparent)
            .accessibilityText('返回上一级').onClick(() => { this.trail.pop(); })
          Text(this.current()).layoutWeight(1).maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
            .fontSize(19).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
          if (this.current() === '性能与资源' && this.online) {
            Button('刷新').fontSize(14).backgroundColor(Color.Transparent).fontColor(this.p.accent).onClick(this.refresh)
          }
        }.width('100%').height(48).padding({ left: 6, right: 10 })
      }
      if (this.trail.length === 1) {
        Scroll(this.home) {
          Column({ space: 12 }) { this.overview() }
            .width('100%').alignItems(HorizontalAlign.Start).padding({ left: 12, right: 12, top: 12, bottom: this.inset + 8 })
        }.layoutWeight(1).width('100%').align(Alignment.TopStart)
          .onAppear(() => this.home.scrollTo({ xOffset: 0, yOffset: this.homeY, animation: false }))
      } else {
        Scroll(this.detail) {
          Column({ space: 12 }) { this.details() }
            .width('100%').alignItems(HorizontalAlign.Start).padding({ left: 14, right: 14, top: 6, bottom: this.inset + 8 })
        }.layoutWeight(1).width('100%').align(Alignment.TopStart)
      }
    }.width('100%').height('100%')
  }
}
