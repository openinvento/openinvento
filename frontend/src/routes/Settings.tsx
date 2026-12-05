import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import BaseScreen from "@/layouts/BaseScreen";
import AdminSettings from "@/components/settings/AdminSettings";
import UserSettings from "@/components/settings/UserSettings";
import { getCurrentSession } from "@/utils/api/auth";

export default function SettingsPage() {
  const { t } = useTranslation();

  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);
  const [activeGroup, setActiveGroup] = useState<"user" | "admin" | null>(null);

  useEffect(() => {
    getCurrentSession()
      .then((session) => setIsAdmin(Boolean(session.user?.is_superuser)))
      .catch(() => setIsAdmin(false));
  }, []);

  return (
    <BaseScreen title={t("settings.title")} headingless={activeGroup !== null}>
      <div className="flex flex-col gap-6">
      {isAdmin !== null && (activeGroup === null || activeGroup === "user") && <section className="flex flex-col gap-1">
        {!activeGroup && <h2 className="text-xl font-semibold">{t("settings.userTab")}</h2>}
        <UserSettings onSectionChange={(open) => setActiveGroup(open ? "user" : null)} />
      </section>}
      {isAdmin === true && (activeGroup === null || activeGroup === "admin") && <section className="flex flex-col gap-1">
        {!activeGroup && <h2 className="text-xl font-semibold">{t("settings.adminTab")}</h2>}
        <AdminSettings onSectionChange={(open) => setActiveGroup(open ? "admin" : null)} />
      </section>}
      </div>
    </BaseScreen>
  );
}
