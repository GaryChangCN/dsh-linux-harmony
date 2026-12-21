// SPDX-License-Identifier: GPL-2.0-only
import { PortRule, validatePorts } from '../runtime/Ports';
import { AppPalette, makePalette } from '../theme/Appearance';

@Component
export struct PortSettings {
  @StorageLink('appPalette') p: AppPalette = makePalette('blue', true);
  openPreview: (link: string) => void = () => {};
  @Prop ports: PortRule[];
  @Prop online: boolean;
  @Prop ready: boolean;
  updatePorts: (host: number, guest: number) => string = () => '';
  @State private host: string = '';
  @State private guest: string = '';
  @State private error: string = '';

  private add(): void {
    const host = this.host || this.guest;
    this.error = validatePorts(host, this.guest, this.ports);
    if (this.error) return;
    this.error = this.updatePorts(Number(host), Number(this.guest));
    if (!this.error) {
      this.host = '';
      this.guest = '';
      this.getUIContext().getFocusController().clearFocus();
    }
  }

  @Builder
  rule(item: PortRule) {
    Row({ space: 6 }) {
      Column({ space: 4 }) {
        Text('127.0.0.1:' + item.host).fontWeight(FontWeight.Medium).fontSize(16)
          .fontColor(this.p.foreground).copyOption(CopyOptions.LocalDevice)
        Text('转发至 Linux :' + item.guest).fontSize(13).fontColor(this.p.secondary)
      }.layoutWeight(1).alignItems(HorizontalAlign.Start)
      Button('打开').fontSize(14).fontColor(this.p.accent).backgroundColor(this.p.selected)
        .height(40).padding({ left: 12, right: 12 }).enabled(this.online)
        .accessibilityText('在浏览器打开端口 ' + item.host).onClick(() => this.openPreview('http://127.0.0.1:' + item.host + '/'))
      Button('关闭').height(40).padding(6).fontColor(this.p.warning).fontSize(14)
        .backgroundColor(Color.Transparent).enabled(this.online)
        .accessibilityText('关闭端口 ' + item.host + ' 的映射')
        .onClick(() => { this.error = this.updatePorts(item.host, 0); })
    }.width('100%').padding(12).backgroundColor(this.p.surface).borderRadius(16)
  }

  build() {
    Column({ space: 12 }) {
      Column({ space: 6 }) {
        Row() {
          Text('DSH 对话与登录').fontSize(16).fontWeight(FontWeight.Medium).fontColor(this.p.foreground)
          Blank()
          if (!this.online) {
            Text('等待 Linux').fontSize(13).fontColor(this.p.muted)
          } else if (!this.ports.some((port: PortRule) => port.host === 8080)) {
            Text('映射失败').fontSize(13).fontColor(this.p.warning)
          } else {
            Text(this.ready ? '已映射' : '等待服务').fontSize(13).fontColor(this.p.accent)
          }
        }.width('100%')
        Text('127.0.0.1:8080  →  10.0.2.15:8080').fontSize(14).fontColor(this.p.secondary)
        Text('内置浏览器通过此端口完成登录回调，无需另加映射。')
          .fontSize(13).lineHeight(20).fontColor(this.p.muted)
      }.width('100%').alignItems(HorizontalAlign.Start).padding(16).backgroundColor(this.p.surface).borderRadius(16)
      Text('开发服务').fontWeight(FontWeight.Bold).fontSize(15).fontColor(this.p.foreground)
      ForEach(this.ports, (item: PortRule) => {
        if (item.host !== 8080) { this.rule(item) }
      }, (item: PortRule) => item.host + '-' + item.guest)
      Column({ space: 10 }) {
        Row({ space: 8 }) {
          Column({ space: 6 }) {
            Text('Linux 端口').fontSize(13).fontColor(this.p.secondary)
            TextInput({ text: this.guest, placeholder: '例如 5173' }).type(InputType.Number).maxLength(5)
              .fontColor(this.p.foreground).backgroundColor(this.p.raised).placeholderColor(this.p.muted)
              .onChange((value: string) => { this.guest = value; this.error = ''; })
          }.layoutWeight(1).alignItems(HorizontalAlign.Start)
          Column({ space: 6 }) {
            Text('手机端口').fontSize(13).fontColor(this.p.secondary)
            TextInput({ text: this.host, placeholder: this.guest || '默认同号' }).type(InputType.Number).maxLength(5)
              .fontColor(this.p.foreground).backgroundColor(this.p.raised).placeholderColor(this.p.muted)
              .onChange((value: string) => { this.host = value; this.error = ''; })
          }.layoutWeight(1).alignItems(HorizontalAlign.Start)
        }.width('100%')
        Row({ space: 6 }) {
          ForEach(['3000', '5173', '8000'], (port: string) => {
            Button(port).fontSize(14).height(36).layoutWeight(1).padding(0)
              .fontColor(this.p.accent).backgroundColor(this.p.raised)
              .onClick(() => { this.guest = port; this.host = ''; this.error = ''; })
          })
        }.width('100%')
        if (this.error) {
          Text(this.error).fontSize(13).fontColor(this.p.warning).width('100%')
        }
        Button('添加映射').width('100%').height(44).fontSize(15).fontColor(this.p.onAccent)
          .backgroundColor(this.p.accent).enabled(this.online && !!this.guest).onClick(() => this.add())
      }.padding(14).borderRadius(16).width('100%').backgroundColor(this.p.surface)
      Text('支持 0.0.0.0、10.0.2.15 和 127.0.0.1。可在项目目录运行')
        .fontSize(14).lineHeight(21).fontColor(this.p.secondary)
      Text('python3 -m http.server 8000 --bind 0.0.0.0').fontSize(13).fontFamily('monospace')
        .copyOption(CopyOptions.LocalDevice).fontColor(this.p.foreground).backgroundColor(this.p.surface)
        .padding(12).width('100%').borderRadius(10)
      Text('选择 8000，添加映射后点「打开」。其他本机应用也能访问映射的 TCP 端口。关闭映射会停止接收新连接，重启 Linux 后需重新添加。')
        .fontSize(13).lineHeight(20).fontColor(this.p.muted)
    }.width('100%').alignItems(HorizontalAlign.Start)
  }
}
