// SPDX-License-Identifier: GPL-2.0-only
import { common } from '@kit.AbilityKit';
import { ordinaryPage } from './BrowserLinks';

export async function launchBrowser(context: common.UIAbilityContext, link: string): Promise<void> {
  if (!ordinaryPage(link)) throw new Error('Unsupported external destination');
  try {
    await context.startAbility({
      action: 'ohos.want.action.viewData', entities: ['entity.system.browsable'], uri: link
    });
  } catch (_) {
    await context.openLink(link, { appLinkingOnly: false });
  }
}

export async function openHarmoSail(context: common.UIAbilityContext): Promise<void> {
  const detail = '://appgallery.huawei.com/app/detail?id=cn.garychang.harmonsail';
  try {
    await context.startAbility({ action: 'ohos.want.action.appdetail', uri: 'store' + detail });
  } catch (_) {
    await launchBrowser(context, 'https' + detail);
  }
}
