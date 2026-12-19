import { common } from '@kit.AbilityKit';
import { AppPalette, makePalette } from '../theme/Appearance';
import { PrivacyContent } from '../components/PrivacyContent';
import { readPrivacyPolicy, savePrivacyConsent } from '../privacy/PrivacyPolicy';

@Entry
@Component
struct Privacy {
  @StorageLink('appPalette') palette: AppPalette = makePalette('blue', true);
  @State private busy: boolean = false;

  private async accept(): Promise<void> {
    if (this.busy) return;
    this.busy = true;
    try {
      const context = this.getUIContext().getHostContext()!;
      await savePrivacyConsent(context, readPrivacyPolicy(context).version);
      const destination = AppStorage.get<string>('privacyDestination') ?? 'pages/Index';
      await this.getUIContext().getRouter().replaceUrl({ url: destination });
    } catch (_) {
      this.getUIContext().getPromptAction().showToast({ message: '未能保存或打开应用，请重试' });
    } finally {
      this.busy = false;
    }
  }

  private leave(): void {
    const context = this.getUIContext().getHostContext() as common.UIAbilityContext;
    context.terminateSelf().catch(() => {
      this.getUIContext().getPromptAction().showToast({ message: '请从系统最近任务关闭应用' });
    });
  }

  onBackPress(): boolean {
    this.leave();
    return true;
  }

  build() {
    Column({ space: 14 }) {
      Scroll() {
        Column({ space: 16 }) {
          Image($r('app.media.mark')).width(44).height(44).fillColor(this.palette.accent).accessibilityLevel('no')
          PrivacyContent()
        }.width('100%').alignItems(HorizontalAlign.Start)
      }.layoutWeight(1).width('100%').id('privacy-content')
      Button(this.busy ? '正在准备…' : '同意并继续').id('privacy-accept').width('100%').enabled(!this.busy)
        .backgroundColor(this.palette.accent).fontColor(this.palette.onAccent).onClick(() => this.accept())
      Button('不同意并退出').id('privacy-decline').width('100%').enabled(!this.busy)
        .backgroundColor(this.palette.surface).fontColor(this.palette.foreground).onClick(() => this.leave())
    }.width('100%').height('100%').padding(24).backgroundColor(this.palette.background)
  }
}
