// SPDX-License-Identifier: GPL-2.0-only
import { bundleManager } from '@kit.AbilityKit';
import { util } from '@kit.ArkTS';
import { LinuxInfo } from '../input/TerminalSessions';
import { AppPalette, makePalette } from '../theme/Appearance';
import { AppearanceSettings } from './AppearanceSettings';
import { PrivacyContent } from './PrivacyContent';

@Component
export struct SettingsPanel {
  @StorageLink('appPalette') p: AppPalette = makePalette('blue', true);
  @StorageLink('dshMemory') memory: number = 1536;
  @StorageLink('dshCpus') cpus: number = 0;
  @StorageLink('linuxBackgroundNotice') notice: string = '切到后台后，任务可能被系统暂停。';
  @Link @Watch('resetScroll') trail: string[];
  @Prop status: string;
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
  done: () => void = () => {};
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
        SymbolGlyph($r('sys.symbol.chevron_right')).fontSize(16).fontColor([this.p.muted]).accessibilityLevel('no')
      }.width('100%').padding({ left: 16, right: 16, top: 13, bottom: 13 })
    }.width('100%').padding(0).borderRadius(12).backgroundColor(this.p.raised)
      .onClick(() => {
        if (path) this.showLicense(label, path);
        else this.open(label);
      })
  }

  @Builder
  action(label: string, run: () => void, enabled: boolean = true, warning: boolean = false) {
    Button(label, { type: ButtonType.Normal }).width('100%').height(46).fontSize(15).borderRadius(12)
      .fontColor(warning ? this.p.warning : this.p.accent).backgroundColor(this.p.raised)
      .enabled(enabled).onClick(run)
  }

  @Builder
  item(label: string, value: string) {
    Row({ space: 12 }) {
      Text(label).fontColor(this.p.secondary).fontSize(14)
      Text(value).fontColor(this.p.foreground).fontSize(14).layoutWeight(1).textAlign(TextAlign.End)
        .copyOption(CopyOptions.LocalDevice)
    }.width('100%').padding({ top: 5, bottom: 5 })
  }

  @Builder
  overview() {
    this.section('App 设置')
    this.row('外观设置', '跟随系统、浅色、深色与配色')
    this.section('运行与交互')
    this.row('DSH 服务', this.status + ' · 页面连接与服务管理')
    this.row('后台与休眠', '暂停 Linux 并保留当前会话')
    this.row('终端', '会话管理、输入与快捷键')
    this.section('系统')
    this.row('性能与资源', this.info ? this.info.distribution + ' · ' + this.info.cpus + ' 核 · ' +
      Math.round(this.info.memoryBytes / 1048576) + ' MiB' : 'CPU、内存与存储空间')
    this.row('启动耗时', this.totalMs ? (this.restartSample ? '重启服务' : '本次启动') + ' · ' +
      this.totalMs + ' ms' : 'Linux、服务与页面加载')
    this.section('关于')
    this.row('关于 DSH Linux', '版本、隐私说明与开源许可')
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
        this.item('系统', this.info.distribution + ' · ' + this.info.architecture)
        this.item('内核', this.info.kernel)
        this.item('CPU', this.info.cpus + ' 核')
        this.item('已用内存', Math.round(this.info.memoryUsedBytes / 1048576) + ' / ' +
          Math.round(this.info.memoryBytes / 1048576) + ' MiB')
        Progress({ value: this.info.memoryUsedBytes, total: this.info.memoryBytes })
          .width('100%').color(this.p.accent).backgroundColor(this.p.border)
        this.item('已用磁盘', (this.info.usedBytes / 1073741824).toFixed(2) + ' / ' +
          (this.info.totalBytes / 1073741824).toFixed(2) + ' GiB')
        Progress({ value: this.info.usedBytes, total: this.info.totalBytes })
          .width('100%').color(this.p.accent).backgroundColor(this.p.border)
        this.item('可用磁盘', (this.info.freeBytes / 1073741824).toFixed(2) + ' GiB')
      }.padding(16).borderRadius(12).backgroundColor(this.p.raised)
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
    if (this.current() === '外观设置') {
      AppearanceSettings()
    } else if (this.current() === '性能与资源') {
      this.resources()
    } else if (this.current() === '启动耗时') {
      this.section(this.restartSample ? '最近一次重启服务' : '本次启动')
      if (!this.restartSample) {
        this.item('镜像准备', this.diskMs ? this.diskMs + ' ms' : '—')
        this.item('Linux', this.linuxMs ? this.linuxMs + ' ms' : '—')
      }
      this.item('DSH', this.serviceMs ? this.serviceMs + ' ms' : '—')
      this.item('页面加载', this.pageMs ? this.pageMs + ' ms' : '—')
      Divider().color(this.p.border)
      this.item('合计', this.totalMs ? this.totalMs + ' ms' : '—')
      if (this.resumeNote) { this.note(this.resumeNote) }
    } else if (this.current() === 'DSH 服务') {
      this.item('DeepSeek Harness', this.status)
      if (this.canReload) { this.action('重新连接页面', this.reload) }
      if (this.online) {
        if (this.phase === 'ready' || this.phase === 'starting') {
          this.action('重启服务', () => this.confirm(true))
          this.action('停止服务', () => this.confirm(false), true, true)
          this.note('重启或停止服务会中断当前对话任务，独立终端会继续运行。')
        } else if (this.phase !== 'stopping') {
          this.action('启动服务', this.retry)
        }
      }
      this.note('在对话页的官方设置中管理模型、密钥和工具权限。')
    } else if (this.current() === '后台与休眠') {
      this.note(this.notice)
      this.section('休眠 Linux')
      this.note('暂停对话与终端任务并返回桌面。重新打开时会尝试从内存恢复，系统回收进程后需要冷启动。')
      this.action('休眠 Linux', this.sleep, this.canSleep)
      if (!this.canSleep) { this.note('请等待服务和页面可用，并完成文件传输。') }
      if (this.resumeNote) { this.note(this.resumeNote) }
    } else if (this.current() === '终端') {
      this.section('会话')
      this.note('在终端左上角打开会话列表。最多同时运行 8 个终端，点会话右侧的更多按钮可重命名或关闭。')
      this.section('输入')
      this.note('轻点终端输入命令，按回车执行。Tab 补全，↑ ↓ 查找历史命令，Ctrl+C 中断当前任务。点 Ctrl 可选择更多组合键。')
      this.section('历史输出')
      this.note('查看较早输出时会暂停跟随。长按选取文字，点「到底」回到最新输出。')
    } else if (this.current() === '关于 DSH Linux') {
      this.item('DSH Linux', this.version)
      this.note('基于 HarmoSail 和 DeepSeek Harness 的第三方客户端。')
      this.row('隐私说明', '查看说明或撤回同意')
      this.row('开源许可', '应用与运行库')
    } else if (this.current() === '隐私说明') {
      PrivacyContent()
      this.action('撤回同意并退出', () => {
        this.getUIContext().showAlertDialog({ title: '撤回同意并退出？', message: '运行中的任务会中断，已保存的数据不会被删除。',
          primaryButton: { value: '取消', action: () => {} },
          secondaryButton: { value: '退出', action: this.revoke } });
      }, true, true)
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
      Row({ space: 10 }) {
        if (this.trail.length === 1) {
          Image($r('app.media.mark')).width(26).height(26).fillColor(this.p.accent)
        } else {
          Button({ type: ButtonType.Normal }) {
            SymbolGlyph($r('sys.symbol.chevron_left')).fontSize(20).fontColor([this.p.secondary])
          }.width(38).height(38).padding(0).borderRadius(10).backgroundColor(this.p.raised)
            .accessibilityText('返回上一级').onClick(() => { this.trail.pop(); })
        }
        Text(this.current()).layoutWeight(1).maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
          .fontSize(20).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
        if (this.current() === '性能与资源' && this.online) {
          Button('刷新').fontSize(14).backgroundColor(Color.Transparent).fontColor(this.p.accent).onClick(this.refresh)
        }
        Button('完成').fontSize(14).padding(8).backgroundColor(Color.Transparent).fontColor(this.p.secondary)
          .onClick(this.done)
      }.width('100%').padding({ left: 16, right: 12, top: 10, bottom: 10 })
      Divider().color(this.p.border)
      if (this.trail.length === 1) {
        Scroll(this.home) {
          Column({ space: 8 }) { this.overview() }
            .width('100%').alignItems(HorizontalAlign.Start).padding({ left: 16, right: 16, top: 6, bottom: 24 })
        }.layoutWeight(1).width('100%').align(Alignment.TopStart)
          .onAppear(() => this.home.scrollTo({ xOffset: 0, yOffset: this.homeY, animation: false }))
      } else {
        Scroll(this.detail) {
          Column({ space: 12 }) { this.details() }
            .width('100%').alignItems(HorizontalAlign.Start).padding({ left: 20, right: 20, top: 14, bottom: 32 })
        }.layoutWeight(1).width('100%').align(Alignment.TopStart)
      }
    }.width('100%').height('100%')
  }
}
