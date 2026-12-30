import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '@/lib/theme';

export function MoreLess({ more }: { more: boolean }) {
  const t = useTheme();
  return (
    <View style={[styles.tag, { backgroundColor: more ? t.yesBg : t.noBg }]}>
      <Text style={[styles.text, { color: more ? t.yes : t.no }]}>{more ? '▲ MORE' : '▼ LESS'}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  tag: { borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, alignSelf: 'flex-start' },
  text: { fontWeight: '800', fontSize: 13, letterSpacing: 0.3 },
});
