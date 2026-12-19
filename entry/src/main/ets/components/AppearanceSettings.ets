// SPDX-License-Identifier: GPL-2.0-only
import { common } from '@kit.AbilityKit';
import { AppPalette, makePalette, saveAppearance } from '../theme/Appearance';

@Component
export struct AppearanceSettings {
  @StorageLink('appPalette') palette: AppPalette = makePalette('blue', true);
  @StorageLink('appearanceMode') mode: string = 'system';
  @StorageLink('appearanceAccent') accent: string = 'blue';

  private update(key: string, value: string): void {
    if (value === (key === 'mode' ? this.mode : this.accent)) return;
    const ui = this.getUIContext();
    if (!saveAppearance(ui.getHostContext() as common.UIAbilityContext, key, value)) {
      ui.getPromptAction().showToast({ message: '外观设置未能保存，请重试' });
    }
  }

  @Builder
  modeButton(label: string, id: string) {
    Button(label, { type: ButtonType.Normal }).id('appearance-mode-' + id).layoutWeight(1).height(42)
      .borderRadius(10).fontSize(14).fontWeight(this.mode === id ? FontWeight.Bold : FontWeight.Medium)
      .backgroundColor(this.mode === id ? this.palette.selected : this.palette.raised)
      .fontColor(this.mode === id ? this.palette.selectedText : this.palette.secondary)
      .accessibilitySelected(this.mode === id).onClick(() => { this.update('mode', id); })
  }

  @Builder
  accentButton(label: string, id: string) {
    Button({ type: ButtonType.Normal }) {
      Row({ space: 10 }) {
        Rect().width(22).height(22).radius(22).fill(makePalette(id, this.palette.dark).accent)
        Text(label).fontSize(15).fontColor(this.palette.foreground)
        Blank()
        if (this.accent === id) { Text('✓').fontSize(18).fontColor(this.palette.accent) }
      }.width('100%').padding(14)
    }.id('appearance-accent-' + id).height(56).width('100%').padding(0).borderRadius(12)
      .backgroundColor(this.accent === id ? this.palette.selected : this.palette.raised)
      .accessibilityText(label).accessibilitySelected(this.accent === id)
      .onClick(() => { this.update('accent', id); })
  }

  build() {
    Column({ space: 16 }) {
      Text('模式').fontSize(15).fontWeight(FontWeight.Medium).fontColor(this.palette.foreground)
      Row({ space: 8 }) {
        this.modeButton('跟随系统', 'system')
        this.modeButton('浅色', 'light')
        this.modeButton('深色', 'dark')
      }.width('100%')
      Text('配色').fontSize(15).fontWeight(FontWeight.Medium).fontColor(this.palette.foreground).margin({ top: 8 })
      Grid() {
        GridItem() { this.accentButton('绿', 'green') }
        GridItem() { this.accentButton('蓝', 'blue') }
        GridItem() { this.accentButton('紫', 'purple') }
        GridItem() { this.accentButton('石墨', 'graphite') }
      }.columnsTemplate('1fr 1fr').columnsGap(10).rowsGap(10).height(122)
    }.width('100%').alignItems(HorizontalAlign.Start)
  }
}
