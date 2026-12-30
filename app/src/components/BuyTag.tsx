import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '@/lib/theme';

// The exact Kalshi order: "BUY NO 47¢", or "NO 24 × 39¢" for a logged bet.
export function BuyTag({ side, price, contracts }: { side: string | null; price: number | null; contracts?: number }) {
  const t = useTheme();
  const no = side === 'no';
  const cents = price === null ? '' : ` ${Math.round(price * 100)}¢`;
  const label = contracts ? `${side?.toUpperCase()} ${contracts} ×${cents}` : `BUY ${side?.toUpperCase()}${cents}`;
  return (
    <View style={[styles.tag, { backgroundColor: no ? t.noBg : t.yesBg }]}>
      <Text style={[styles.text, { color: no ? t.no : t.yes }]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  tag: { borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, alignSelf: 'flex-start' },
  text: { fontWeight: '800', fontSize: 13, letterSpacing: 0.3 },
});
