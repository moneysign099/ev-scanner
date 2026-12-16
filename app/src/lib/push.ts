import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Platform } from 'react-native';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldPlaySound: true,
    shouldSetBadge: false,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
});

/** Ask for permission and return this device's Expo push token. */
export async function registerForPush(): Promise<string> {
  if (!Device.isDevice) {
    throw new Error('Push alerts need a physical phone.');
  }
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('edges', {
      name: 'New +EV bets',
      importance: AndroidImportance.HIGH,
    });
  }
  const current = await Notifications.getPermissionsAsync();
  let status = current.status;
  if (status !== 'granted') {
    status = (await Notifications.requestPermissionsAsync()).status;
  }
  if (status !== 'granted') {
    throw new Error('Notifications are turned off for this app in Settings.');
  }
  const projectId = Constants?.expoConfig?.extra?.eas?.projectId ?? Constants?.easConfig?.projectId;
  if (!projectId) {
    throw new Error('Run `npx eas-cli@latest init` once so the app has an EAS project id.');
  }
  const { data } = await Notifications.getExpoPushTokenAsync({ projectId });
  return data;
}
