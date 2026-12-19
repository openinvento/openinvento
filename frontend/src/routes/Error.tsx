import { Button } from "@/components/ui/button";
import { useTranslation } from "react-i18next";
import { useRouteError, Link } from "react-router";

export default function ErrorPage() {
  const { t } = useTranslation();
  const error = useRouteError() as Error;
  console.error(error);

  return (
    <div style={{ padding: "40px", textAlign: "center" }}>
      <h1><b>{t("errorPage.title")}</b></h1>
      <p>{t("errorPage.message")}</p>
      <p>
        <i>{error.name || error.message}</i>
      </p>
      <Button>
        <Link to="/">{t("errorPage.back")}</Link>
      </Button>
    </div>
  );
}
