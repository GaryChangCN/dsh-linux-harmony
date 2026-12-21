// SPDX-License-Identifier: GPL-2.0-only
import { webview } from '@kit.ArkWeb';
import { AppPalette, makePalette } from '../theme/Appearance';
import { isLoginCallback, isLoginCompletion, isLoginLink, isPreview, loginNavigation,
  ordinaryPage, pageHost } from '../runtime/BrowserLinks';

// One controller per presentation. Never navigate the authenticated chat Web
// or give a remote document its injected scripts, native bridge or cookies.
export class BrowserSession {
  controller: webview.WebviewController = new webview.WebviewController();
  start: string;
  login: boolean;
  callback: boolean = false;

  constructor(link: string) {
    this.start = link;
    this.login = isLoginLink(link);
  }

  back(): boolean {
    try {
      if (!this.callback && this.controller.accessBackward()) {
        this.controller.backward();
        return true;
      }
    } catch (_) {}
    return false;
  }
}

@Component
export struct MiniBrowser {
  @StorageLink('appPalette') p: AppPalette = makePalette('blue', true);
  session: BrowserSession = new BrowserSession('');
  dismiss: (session: BrowserSession) => void = () => {};
  external: (link: string) => void = () => {};
  @State private host: string = '';
  @State private progress: number = 0;
  @State private problem: string = '';
  @State private exchanging: boolean = false;
  private active: boolean = true;

  aboutToAppear(): void {
    this.host = pageHost(this.session.start);
  }

  aboutToDisappear(): void {
    this.active = false;
  }

  private close(): void {
    if (!this.active) return;
    this.active = false;
    this.dismiss(this.session);
  }

  private intercept(link: string): boolean {
    if (!this.active) return true;
    if (this.session.login) {
      if (isLoginCompletion(link)) {
        // DSH responds to the callback with a redirect after committing.
        // Leave the actual account state to the original DSH page.
        this.close();
        return true;
      }
      if (loginNavigation(link)) {
        if (isLoginCallback(link)) {
          this.session.callback = true;
          this.exchanging = true;
        }
        return false;
      }
    } else if (ordinaryPage(link) && (!isPreview(link) ||
      pageHost(link) === pageHost(this.session.start))) {
      return false;
    }
    this.problem = '此页面无法在当前窗口打开';
    return true;
  }

  private fail(link: string): void {
    if (this.session.login && (isLoginCallback(link) || this.session.callback)) {
      this.problem = '请返回对话页查看登录结果。如未完成，请重新登录。';
    } else {
      this.problem = '网页加载失败，请检查网络或服务是否可用。';
    }
  }

  private reload(): void {
    if (this.session.callback) return;
    this.problem = '';
    try { this.session.controller.refresh(); }
    catch (_) { this.fail(this.session.start); }
  }

  private openExternal(): void {
    if (this.session.login) return;
    try {
      const current = this.session.controller.getUrl();
      this.external(ordinaryPage(current) ? current : this.session.start);
    } catch (_) { this.external(this.session.start); }
  }

  @Builder
  tool(icon: Resource, label: string, action: () => void) {
    Button({ type: ButtonType.Circle }) {
      SymbolGlyph(icon).fontSize(19).fontColor([this.p.foreground])
    }.width(42).height(42).padding(0).backgroundColor(Color.Transparent)
      .accessibilityText(label).onClick(action)
  }

  build() {
    Column() {
      Row({ space: 2 }) {
        this.tool($r('sys.symbol.xmark'), '关闭网页', () => this.close())
        if (!this.exchanging) {
          this.tool($r('sys.symbol.chevron_left'), '网页后退', () => {
            if (!this.session.back()) this.close();
          })
        }
        Column({ space: 2 }) {
          Text(this.session.login ? (this.exchanging ? '正在确认登录' : 'DeepSeek 登录') : '内置浏览器')
            .fontSize(15).fontWeight(FontWeight.Medium).fontColor(this.p.foreground)
          Text(this.host).fontSize(12).fontColor(this.p.secondary).maxLines(1)
            .textOverflow({ overflow: TextOverflow.Ellipsis })
        }.layoutWeight(1)
        if (!this.exchanging) {
          this.tool($r('sys.symbol.arrow_clockwise'), '刷新网页', () => this.reload())
        }
        if (!this.session.login) {
          Button('系统打开').fontSize(13).height(36).padding({ left: 10, right: 10 })
            .backgroundColor(this.p.selected).fontColor(this.p.selectedText)
            .accessibilityText('用系统浏览器打开').onClick(() => this.openExternal())
        }
      }.width('100%').height(54).padding({ left: 6, right: 6 })
      Progress({ value: this.progress, total: 100 }).width('100%').style({ strokeWidth: 2 })
        .color(this.p.accent).backgroundColor(this.p.border)
        .visibility(this.progress < 100 && !this.problem ? Visibility.Visible : Visibility.Hidden)
      Stack() {
        Web({ src: this.session.start, controller: this.session.controller, incognitoMode: true })
          .width('100%').height('100%').javaScriptAccess(true).domStorageAccess(true)
          .fileAccess(false).geolocationAccess(false).multiWindowAccess(false)
          .onConsole(() => true)
          .onLoadIntercept((e) => e.data.isMainFrame() && this.intercept(e.data.getRequestUrl()))
          .onOverrideUrlLoading((request) => request.isMainFrame() && this.intercept(request.getRequestUrl()))
          .onPageBegin((e) => {
            if (!this.intercept(e.url)) {
              this.host = pageHost(e.url);
              this.problem = '';
            }
          })
          .onProgressChange((e) => { this.progress = e.newProgress; })
          .onWindowExit(() => this.close())
          .onErrorReceive((e) => {
            if (e.request.isMainFrame()) this.fail(e.request.getRequestUrl());
          })
          .onHttpErrorReceive((e) => {
            if (this.session.login && e.request.isMainFrame()) this.fail(e.request.getRequestUrl());
          })
          .onRenderExited(() => this.fail(this.session.start))
        if (this.problem) {
          Column({ space: 16 }) {
            Text(this.problem).fontSize(16).lineHeight(24).fontColor(this.p.foreground).textAlign(TextAlign.Center)
            if (!this.exchanging) {
              Button('重新加载').backgroundColor(this.p.accent).fontColor(this.p.onAccent).onClick(() => this.reload())
            }
            Button(this.session.login ? '返回对话' : '关闭网页')
              .backgroundColor(this.p.raised).fontColor(this.p.accent).onClick(() => this.close())
          }.width('100%').height('100%').padding(32).justifyContent(FlexAlign.Center).backgroundColor(this.p.surface)
        }
      }.layoutWeight(1).width('100%')
    }.width('100%').height('100%').backgroundColor(this.p.background)
  }
}
