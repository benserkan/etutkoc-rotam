import * as React from "react";
import { Ionicons } from "@expo/vector-icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams, useNavigation } from "expo-router";
import { ActivityIndicator, Alert, BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { CurriculumTab } from "@/components/teacher/curriculum-tab";
import { ExamsTab } from "@/components/teacher/exams-tab";
import { ProgramTab } from "@/components/teacher/program-tab";
import { SessionsTab } from "@/components/teacher/sessions-tab";
import { StudentDetailView } from "@/components/teacher/student-detail-view";
import { WaSendDialog } from "@/components/messaging/wa-send-dialog";
import { ApiError } from "@/lib/api";
import {
  deactivateTeacherStudent,
  getTeacherStudent,
  reactivateTeacherStudent,
  teacherKeys,
} from "@/lib/teacher";
import { cn } from "@/lib/utils";
import { PoolWatchView } from "@/components/teacher/pool-watch-view";

type Tab = "genel" | "program" | "mufredat" | "denemeler" | "seanslar";
const TABS: { key: Tab; label: string }[] = [
  { key: "genel", label: "Genel" },
  { key: "program", label: "Program" }, // havuz öğrencisinde: Haftalık havuz
  { key: "mufredat", label: "Müfredat" },
  { key: "denemeler", label: "Denemeler" },
  { key: "seanslar", label: "Seanslar" },
];

export default function TeacherStudentRoute() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const studentId = id ? Number(id) : 0;
  const [tab, setTab] = React.useState<Tab>("genel");
  const [waOpen, setWaOpen] = React.useState(false);
  const [toggling, setToggling] = React.useState(false);
  const qc = useQueryClient();
  // Görüşme modu: öğrenci ekranı görüyor → geri (öğrenci listesi) kapalı, koça özel bölümler gizli.
  const [focus, setFocus] = React.useState(false);
  const navigation = useNavigation();
  React.useEffect(() => {
    navigation.setOptions({ gestureEnabled: !focus });
    if (!focus) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => true);
    return () => sub.remove();
  }, [focus, navigation]);
  const shownTab: Tab = focus && tab === "seanslar" ? "genel" : tab;

  const q = useQuery({
    queryKey: teacherKeys.student(studentId),
    queryFn: () => getTeacherStudent(studentId),
    enabled: studentId > 0,
  });

  function toggleActive() {
    const active = q.data?.student.is_active ?? true;
    Alert.alert(
      active ? "Öğrenciyi pasife al" : "Öğrenciyi aktif et",
      active
        ? "Koçluk sonlanır: öğrenci giriş yapamaz, kotadan düşer. Verileri 3 ay korunur, bu sürede tekrar aktif edebilirsin; 3 ay sonunda kişisel verileri otomatik silinir (KVKK). Silmeden 14 gün önce hatırlatma gelir."
        : "Öğrenci tekrar aktif öğrenci olur.",
      [
        { text: "Vazgeç", style: "cancel" },
        {
          text: active ? "Pasife al" : "Aktif et",
          style: active ? "destructive" : "default",
          onPress: async () => {
            setToggling(true);
            try {
              if (active) await deactivateTeacherStudent(studentId);
              else await reactivateTeacherStudent(studentId);
              await qc.invalidateQueries({ queryKey: teacherKeys.student(studentId) });
              await qc.invalidateQueries({ queryKey: ["teacher", "students"] });
            } catch (e) {
              const err = e as ApiError;
              Alert.alert("İşlem başarısız", err?.message ?? "Bir hata oluştu.");
            } finally {
              setToggling(false);
            }
          },
        },
      ],
    );
  }

  return (
    <SafeAreaView edges={["top"]} className="flex-1 bg-slate-50">
      <View className="flex-row items-center gap-1 px-2 py-2">
        {focus ? (
          <View className="size-10 items-center justify-center">
            <Ionicons name="people" size={22} color="#0e7490" />
          </View>
        ) : (
          <Pressable
            onPress={() => router.back()}
            hitSlop={8}
            className="size-10 items-center justify-center rounded-full active:bg-slate-200"
            accessibilityLabel="Geri"
          >
            <Ionicons name="chevron-back" size={26} color="#334155" />
          </Pressable>
        )}
        <View className="flex-1">
          <Text className="text-base font-semibold text-slate-800">
            {q.data?.student.full_name ?? "Öğrenci"}
          </Text>
          {focus ? <Text className="text-[11px] font-semibold text-brand-700">görüşme modu</Text> : null}
        </View>
        <Pressable
          onPress={() => setFocus((v) => !v)}
          hitSlop={6}
          accessibilityLabel={focus ? "Görüşme modundan çık" : "Görüşme modu"}
          className={cn(
            "mr-1 flex-row items-center gap-1.5 rounded-full px-3 py-2",
            focus ? "bg-brand-700 active:bg-brand-800" : "border border-brand-700 active:bg-brand-50",
          )}
        >
          <Ionicons name={focus ? "exit-outline" : "people-outline"} size={16} color={focus ? "#fff" : "#0e7490"} />
          <Text className={cn("text-xs font-semibold", focus ? "text-white" : "text-brand-700")}>
            {focus ? "Çık" : "Görüşme modu"}
          </Text>
        </Pressable>
      </View>

      {/* Sekmeler */}
      <View className="flex-row gap-1 border-b border-slate-200 px-3">
        {TABS.filter((t) => !(focus && t.key === "seanslar")).map((t) => {
          const active = t.key === shownTab;
          return (
            <Pressable key={t.key} onPress={() => setTab(t.key)} className="flex-1 items-center py-2.5">
              <Text
                numberOfLines={1}
                adjustsFontSizeToFit
                className={cn("text-[13px] font-semibold", active ? "text-brand-700" : "text-slate-400")}
              >
                {t.label}
              </Text>
              <View className={cn("mt-2 h-0.5 w-full rounded-full", active ? "bg-brand-600" : "bg-transparent")} />
            </Pressable>
          );
        })}
      </View>

      {q.isLoading ? (
        <View className="flex-1 items-center justify-center">
          <ActivityIndicator size="large" color="#0e7490" />
        </View>
      ) : q.isError || !q.data ? (
        <View className="flex-1 items-center justify-center gap-3 px-8">
          <Text className="text-center text-base font-semibold text-slate-700">Yüklenemedi</Text>
          <Pressable onPress={() => q.refetch()} className="rounded-xl bg-brand-700 px-5 py-2.5 active:bg-brand-800">
            <Text className="font-semibold text-white">Tekrar dene</Text>
          </Pressable>
        </View>
      ) : shownTab === "genel" ? (
        <StudentDetailView
          data={q.data}
          focus={focus}
          onOpenDev={() => router.push({ pathname: "/teacher-student-dev", params: { id: String(studentId) } })}
          onOpenTopics={() => router.push({ pathname: "/topic-performance", params: { source: "teacher", id: String(studentId) } })}
          onOpenPool={q.data.student.program_mode === "havuz" ? () => setTab("program") : undefined}
          onOpenHistory={() => router.push({ pathname: "/program-history", params: { student: String(studentId) } })}
          onSendWa={focus ? undefined : () => setWaOpen(true)}
          onToggleActive={focus ? undefined : toggleActive}
          togglingActive={toggling}
        />
      ) : shownTab === "program" ? (
        // Havuz modundaki öğrencide gün-gün editör yerine havuz İzle görünümü (web editörünün "İzle" modu).
        q.data.student.program_mode === "havuz" ? <PoolWatchView studentId={studentId} hideFlags={focus} /> : <ProgramTab studentId={studentId} />
      ) : shownTab === "mufredat" ? (
        <CurriculumTab studentId={studentId} />
      ) : shownTab === "denemeler" ? (
        <ScrollView className="flex-1 bg-slate-50">
          <ExamsTab studentId={studentId} />
        </ScrollView>
      ) : (
        <ScrollView className="flex-1 bg-slate-50">
          <SessionsTab studentId={studentId} />
        </ScrollView>
      )}

      <WaSendDialog
        visible={waOpen}
        onClose={() => setWaOpen(false)}
        targetUserId={studentId}
        targetLabel={q.data?.student.full_name}
        defaultCategory="ogrenci"
      />
    </SafeAreaView>
  );
}
