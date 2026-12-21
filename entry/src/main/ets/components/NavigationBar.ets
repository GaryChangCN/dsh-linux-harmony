// SPDX-License-Identifier: GPL-2.0-only
import { deviceInfo } from '@kit.BasicServicesKit';
import { uiMaterial } from '@kit.ArkUI';
import { NAV_SIZE, navFraction, navX, navY } from '../runtime/ChatNavigation';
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

export const AI_NOTICE = '回复由 AI 生成，请核实重要信息';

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
  @Prop activity: string = '';
  onPick: () => void = () => {};

  build() {
    Row({ space: 2 }) {
      ForEach(DESTINATIONS, (item: Destination, index: number) => {
        Button({ type: ButtonType.Capsule }) {
          Column({ space: 1 }) {
            SymbolGlyph(this.tab === index ? item.selected : item.icon).fontSize(20)
              .fontColor([this.tab === index ? this.p.accent : this.p.secondary])
            Text(index === 0 && this.activity ? this.activity : item.title).fontSize(11).fontWeight(FontWeight.Medium)
              .fontColor(this.tab === index ? this.p.accent : this.p.secondary)
          }
        }.layoutWeight(1).height(44).padding(0)
          .backgroundColor(this.tab === index ? this.p.selected : Color.Transparent)
          .accessibilityText(index === 0 && this.activity ? '对话，' + this.activity : item.title).accessibilitySelected(this.tab === index)
          .onClick(() => { this.onPick(); this.tab = index; })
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

// This sits above the existing Web instance. Only the button accepts touches
// while collapsed. The open menu consumes outside taps before they reach Web.
@Component
export struct ChatNavigation {
  @Prop p: AppPalette;
  @Link tab: number;
  @Prop activity: string = '';
  @Link expanded: boolean;
  @StorageLink('chatNavRight') right: boolean = true;
  @StorageLink('chatNavHeight') fraction: number = 0.35;
  @Prop w: number;
  @Prop h: number;
  @State private dx: number = 0;
  @State private dy: number = 0;

  private settle(): void {
    const right = navX(this.w, this.right, this.dx) + NAV_SIZE / 2 >= this.w / 2;
    const fraction = navFraction(this.h, navY(this.h, this.fraction, this.dy));
    this.getUIContext().animateTo({ duration: 180, curve: Curve.EaseOut }, () => {
      this.right = right;
      this.fraction = fraction;
      this.dx = 0;
      this.dy = 0;
    });
  }

  private toggle(open: boolean): void {
    this.getUIContext().animateTo({ duration: 160, curve: Curve.EaseOut }, () => {
      this.expanded = open;
    });
  }

  build() {
    Stack({ alignContent: Alignment.TopStart }) {
      if (this.expanded) {
        Column().width('100%').height('100%').backgroundColor('#33000000')
          .accessibilityText('收起导航').onClick(() => this.toggle(false))
          .transition(TransitionEffect.OPACITY)
        Column({ space: 6 }) {
          CompactNavigation({ activity: this.activity, p: this.p, tab: $tab, onPick: () => { this.expanded = false; } })
          Text(AI_NOTICE).fontSize(12).fontColor(this.p.secondary)
            .padding({ left: 12, right: 12, top: 4, bottom: 4 })
            .backgroundColor(this.p.overlay).borderRadius(12)
            .onClick(() => this.toggle(false))
        }.width('100%')
          .position({ x: 0, y: Math.max(0, Math.min(this.h - 96, navY(this.h, this.fraction) - 3)) })
          .transition(TransitionEffect.OPACITY.combine(TransitionEffect.scale({
            x: 0.7, y: 0.85, centerX: this.right ? '95%' : '5%', centerY: '30%'
          })))
      } else if (this.w > 0 && this.h > 0) {
        Button({ type: ButtonType.Circle }) {
          Stack() {
            Image($r('app.media.mark')).width(24).height(24).fillColor(this.p.accent)
              .draggable(false).accessibilityLevel('no')
            if (this.activity) {
              Circle().width(7).height(7).fill(this.activity === '待审批' ? this.p.warning : this.p.accent)
                .position({ x: 29, y: 5 }).accessibilityLevel('no')
            }
          }.width(NAV_SIZE).height(NAV_SIZE)
        }.width(NAV_SIZE).height(NAV_SIZE).padding(0)
          .backgroundColor(this.p.dark ? '#D5232324' : '#E6FFFFFF')
          .backgroundBlurStyle(BlurStyle.COMPONENT_THICK, {
            colorMode: this.p.dark ? ThemeColorMode.DARK : ThemeColorMode.LIGHT
          })
          .border({ width: 0.5, color: this.p.dark ? '#36FFFFFF' : '#18000000' })
          .shadow({ radius: 12, offsetY: 3, color: '#26000000' })
          .id('chat-navigation')
          .accessibilityText(this.activity ? '展开导航，' + this.activity : '展开导航').accessibilityDescription('轻点切换页面，拖动可调整位置')
          .onClick(() => this.toggle(true))
          .gesture(PanGesture({ distance: 6 })
            .onActionUpdate((event: GestureEvent) => {
              this.dx = event.offsetX;
              this.dy = event.offsetY;
            })
            .onActionEnd(() => this.settle())
            .onActionCancel(() => { this.dx = 0; this.dy = 0; }))
          .transition(TransitionEffect.OPACITY)
      }
    }.width(this.expanded ? '100%' : NAV_SIZE).height(this.expanded ? '100%' : NAV_SIZE)
      .position({
        x: this.expanded ? 0 : navX(this.w, this.right, this.dx),
        y: this.expanded ? 0 : navY(this.h, this.fraction, this.dy)
      })
  }
}
