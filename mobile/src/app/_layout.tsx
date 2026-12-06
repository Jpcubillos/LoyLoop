import { Stack } from "expo-router";
import {
  useFonts,
  Inter_400Regular,
  Inter_500Medium,
  Inter_600SemiBold,
  Inter_700Bold,
} from "@expo-google-fonts/inter";
import { ActivityIndicator, View } from "react-native";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { AppearanceProvider } from "@/components/AppearanceProvider";
import { TabUiProvider } from "@/components/TabUiProvider";
import { SessionLifecycle } from "@/components/SessionLifecycle";

export default function TabLayout() {
  const [loaded, error] = useFonts({
    Inter_400Regular,
    Inter_500Medium,
    Inter_600SemiBold,
    Inter_700Bold,
  });
  if (!loaded && !error)
    return (
      <View style={{ flex: 1, justifyContent: "center" }}>
        <ActivityIndicator color="#FF6B6B" />
      </View>
    );
  return (
    <SafeAreaProvider>
      <AppearanceProvider>
        <SessionLifecycle />
        <StatusBar style="dark" />
        <TabUiProvider>
        <Stack
          screenOptions={{
            headerShown: false,
            contentStyle: { backgroundColor: "#fff" },
          }}
        >
          <Stack.Screen name="escanear" options={{ presentation: "modal" }} />
          <Stack.Screen name="qr" options={{ presentation: "modal" }} />
          <Stack.Screen name="identificacion" options={{ presentation: "modal" }} />
        </Stack>
        </TabUiProvider>
      </AppearanceProvider>
    </SafeAreaProvider>
  );
}
