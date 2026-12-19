// SPDX-License-Identifier: GPL-2.0-only
import { deviceInfo } from '@kit.BasicServicesKit';
import { uiMaterial } from '@kit.ArkUI';
import { AppPalette } from '../theme/Appearance';

interface Destination {
  title: string;
  icon: Resource;
  selected: Resource;
}

export const DESTINATIONS: Destination[] = [
  { title: '对话', icon: $r('sys.symbol.message'), selected: $r('sys.symbol.message_fill') },
  { title: '文件', icon: $r('sys.symbol.folder'), selected: $r('sys.symbol.folder_fill') },
  { title: '终端', icon: $r('sys.symbol.code_square'), selected: $r('sys.symbol.code_square_fill') },
  { title: '设置', icon: $r('sys.symbol.gearshape'), selected: $r('sys.symbol.gearshape_fill') }
];

// Shared dimensions keep the last interactive row just above the floating bar.
export const TAB_HEIGHT = 50;
export const TAB_MARGIN = 6;
export const TAB_INSET = TAB_HEIGHT + TAB_MARGIN + 4;

// apiAvailable itself was introduced with API 26.
export const FLOATING_TABS = deviceInfo.sdkApiVersion >= 26 && deviceInfo.apiAvailable('26.0.0');

export class NavigationBar implements AttributeModifier<TabsAttribute> {
  private hidden: boolean;

  constructor(hidden: boolean = false) {
    this.hidden = hidden;
  }

  applyNormalAttribute(tabs: TabsAttribute): void {
    tabs.barOverlap(true).vertical(false);
    if (deviceInfo.sdkApiVersion >= 26) {
      if (deviceInfo.apiAvailable('26.0.0')) {
        tabs.barFloatingStyle(this.hidden ? undefined : {
          barBottomMargin: TAB_MARGIN,
          systemMaterial: new uiMaterial.ImmersiveMaterial({
            style: uiMaterial.ImmersiveStyle.ULTRA_THIN, interactive: true, applyShadow: true
          })
        });
      }
    }
  }
}

// API 24 and 25 keep the same Tabs content and selection, with a blurred
// capsule in place of the unavailable system floating tab bar.
@Component
export struct CompactNavigation {
  @Prop p: AppPalette;
  @Link tab: number;

  build() {
    Row({ space: 2 }) {
      ForEach(DESTINATIONS, (item: Destination, index: number) => {
        Button({ type: ButtonType.Capsule }) {
          Column({ space: 1 }) {
            SymbolGlyph(this.tab === index ? item.selected : item.icon).fontSize(20)
              .fontColor([this.tab === index ? this.p.accent : this.p.secondary])
            Text(item.title).fontSize(11).fontWeight(FontWeight.Medium)
              .fontColor(this.tab === index ? this.p.accent : this.p.secondary)
          }
        }.layoutWeight(1).height(44).padding(0)
          .backgroundColor(this.tab === index ? this.p.selected : Color.Transparent)
          .accessibilityText(item.title).accessibilitySelected(this.tab === index)
          .onClick(() => { this.tab = index; })
      }, (item: Destination) => item.title)
    }.width('91%').constraintSize({ maxWidth: 440 }).height(TAB_HEIGHT).padding(3)
      .borderRadius(TAB_HEIGHT / 2).backgroundColor(this.p.dark ? '#88232324' : '#99FFFFFF')
      .backgroundBlurStyle(BlurStyle.COMPONENT_THICK, {
        colorMode: this.p.dark ? ThemeColorMode.DARK : ThemeColorMode.LIGHT
      })
      .border({ width: 0.5, color: this.p.dark ? '#36FFFFFF' : '#CCFFFFFF' })
      .shadow({ radius: 18, offsetY: 4, color: '#20000000' }).margin({ bottom: TAB_MARGIN })
  }
}
