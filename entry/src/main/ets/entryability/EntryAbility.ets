import { applyAppearance, refreshAppearance, initializeAppearance } from '../theme/Appearance';
import { UIAbility, Want, Configuration, ConfigurationConstant, AbilityConstant } from '@kit.AbilityKit';
import { window } from '@kit.ArkUI';
import { hilog } from '@kit.PerformanceAnalysisKit';
import { beginLinuxBackground, cancelLinuxBackground, returnToLinuxForeground } from '../runtime/LinuxBackground';
import guest from 'libharmosail.so';
import { hasPrivacyConsent } from '../privacy/PrivacyPolicy';

export default class EntryAbility extends UIAbility {
  private page: string = 'pages/Index';

  onCreate(want: Want): void {
    initializeAppearance(this.context);
  }
  onWindowStageCreate(stage: window.WindowStage): void {
    AppStorage.setOrCreate<boolean>('keyboardVisible', false);
    stage.getMainWindow().then((main: window.Window) => {
      main.on('keyboardHeightChange', (height: number) => {
        AppStorage.setOrCreate<boolean>('keyboardVisible', height > 0);
      });
    }).catch(() => {});
    AppStorage.setOrCreate<string>('privacyDestination', this.page);
    stage.loadContent(hasPrivacyConsent(this.context) ? this.page : 'pages/Privacy').then(async () => {
      applyAppearance(this.context);
    }, (error: Error) => {
      hilog.error(0x1001, 'HarmoSail', 'Page load failed: %{public}s', error.message);
    }).catch((error: Error) => hilog.warn(0x1001, 'HarmoSail', 'System bar appearance: %{public}s', error.message));
  }
  onConfigurationUpdate(config: Configuration): void {
    const mode = config.colorMode ?? this.context.config.colorMode;
    refreshAppearance(this.context, mode === ConfigurationConstant.ColorMode.COLOR_MODE_DARK);
  }
  onForeground(): void {
    returnToLinuxForeground();
    guest.terminalSessionVisible(true);
    AppStorage.setOrCreate<boolean>('umlForeground', true);
  }
  onMemoryLevel(level: AbilityConstant.MemoryLevel): void {
    if (level === AbilityConstant.MemoryLevel.MEMORY_LEVEL_UI_HIDDEN) {
      return;
    }
    guest.terminalMemoryPressure(level === AbilityConstant.MemoryLevel.MEMORY_LEVEL_CRITICAL ||
      level === AbilityConstant.MemoryLevel.MEMORY_LEVEL_BACKGROUND_CRITICAL);
  }
  onBackground(): void {
    guest.terminalSessionVisible(false);
    AppStorage.setOrCreate<boolean>('umlForeground', false);
    guest.terminalSetMicrophone(false);
    guest.terminalClearLocation();
    beginLinuxBackground(guest.terminalRunning() && !guest.terminalSleeping());
  }
  onDestroy(): void {
    cancelLinuxBackground();
    guest.terminalStop();
    guest.stop();
  }
}
