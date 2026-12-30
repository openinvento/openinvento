import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider, Navigate, type RouteObject } from 'react-router' // 💡 Wichtig: aus 'react-router' importieren
import './index.css'
import StandaloneTopCover from './components/StandaloneTopCover.tsx'
import LoginPage from './routes/auth/Login.tsx'
import SignupPage from './routes/auth/Signup.tsx'
import AppLayout from './layouts/AppLayout.tsx'
import Dashboard from './routes/Dashboard.tsx'
import SettingsPage from './routes/Settings.tsx'
import InventorySettingsPage from './routes/InventorySettings.tsx'
import AreasPage from './routes/inventory/AreasPage.tsx'
import AreaDetailScreen from './routes/inventory/AreaDetailScreen.tsx'
import BoxPage from './routes/inventory/BoxPage.tsx'
import ArticleCreateScreen from './routes/inventory/ArticleCreateScreen.tsx'
import ArticlePage from './routes/inventory/ArticlePage.tsx'
import { TooltipProvider } from "@/components/ui/tooltip"

import './i18n.ts' // Initialize i18next
import ErrorPage from './routes/Error.tsx'
import SearchPage from './routes/inventory/SearchPage.tsx'
import MagicArticleImportPage from './routes/inventory/MagicArticleImportPage.tsx'
import { SessionGuard } from './components/auth/session-guard.tsx'
import ProxyLoginDialog from './components/auth/proxy-login-dialog.tsx'
import { initProxyAuth } from './utils/api/proxy-auth.ts'
import ManageCategoriesAndFieldsPage from './routes/inventory/ManageCategoriesAndFields.tsx'
import ManageCodes from './routes/inventory/ManageCodes.tsx'
import ResetCredentialsPage from './routes/auth/ResetCredentials.tsx'
import EnabledModuleRoute from './components/EnabledModuleRoute.tsx'
import MobileZoomControl from './components/MobileZoomControl.tsx'
import { getPageRegistrations, reserveCorePaths } from './slots/slot-manager'
import ScanRoute from './slots/ScanRoute.tsx'
import BarcodeArticleImportPage from './routes/inventory/BarcodeArticleImport.tsx'
import ScanCode from './routes/ScanCode.tsx'

// Each module registers its slot components and pages in its own index.ts, see src/slots/slot-manager.ts.
import.meta.glob('../modules/*/index.ts', { eager: true })




/* Dark / White mode handling */
function updateTheme() {
  if (
    typeof window !== 'undefined' &&
    (localStorage.theme === 'dark' || 
      (!('theme' in localStorage) && window.matchMedia('(prefers-color-scheme: dark)').matches))
  ) {
    document.documentElement.classList.add('dark');
  } else {
    document.documentElement.classList.remove('dark');
  }
}

updateTheme();

/* Standalone mode handling -> Add 'is-standalone' class to the root element if the app is running in standalone mode */
if (typeof window !== 'undefined') {
  const isIOSOrIPad =
    /iPad|iPhone|iPod/.test(window.navigator.userAgent) ||
    (window.navigator.platform === 'MacIntel' && window.navigator.maxTouchPoints > 1)
  const isStandalone =
    window.matchMedia('(display-mode: standalone)').matches ||
    (window.navigator as Navigator & { standalone?: boolean }).standalone === true

  if (isIOSOrIPad && isStandalone) {
    document.documentElement.classList.add('is-standalone')
  }
}

// Instant reaction when localStorage changes (e.g., from SettingsPage)
if (typeof window !== 'undefined') {
  window.addEventListener('storage', updateTheme);
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', updateTheme);
}


/* Pages below /app: the core pages first, then the pages of modules. */
const coreAppRoutes: RouteObject[] = [
      {
        /* Auto redirect to /app/dashboard */
        index: true, 
        element: <Navigate to="dashboard" replace />,
      },
      {
        path: "dashboard",
        element: <Dashboard />,
      },
      {
        path: "search",
        element: <SearchPage />,
      },
      {
        path: "magic-article-import",
        element: <MagicArticleImportPage />,
      },
      {
        path: "barcode-article-import",
        element: <BarcodeArticleImportPage />,
      },
      {
        path: "areas",
        element: <AreasPage />,
      },
      {
        path: "articles/new",
        element: <ArticleCreateScreen />,
      },
      {
        path: "areas/:areaId/articles/new",
        element: <ArticleCreateScreen />,
      },
      {
        path: "areas/:areaId",
        element: <AreaDetailScreen />,
      },
      {
        path: "boxes/:boxId",
        element: <BoxPage />,
      },
      {
        path: "articles/:articleId",
        element: <ArticlePage />,
      },
      {
        path: "settings", 
        element: <SettingsPage />,
      },
      {
        path: "inventory-settings",
        element: <InventorySettingsPage />,
      },
      {
        path: "inventory-settings/:section",
        element: <InventorySettingsPage />,
      },
      {
        path: "codemanagement", 
        element: <ManageCodes />,
      },
      {
        path: "manage-categories-and-fields", 
        element: <ManageCategoriesAndFieldsPage />,
      },
];

// Pages of modules, registered in frontend/modules/<name>/index.ts. A module can't take over a core page.
reserveCorePaths(coreAppRoutes.map((route) => route.path))
const modulePageRoutes: RouteObject[] = getPageRegistrations()
  .map(({ module, path, component: Page }) => ({
    path,
    // The key makes the check start over when navigating from one module's page to another's.
    element: <EnabledModuleRoute key={module} name={module}><Page /></EnabledModuleRoute>,
  }))

const appRoutes = [...coreAppRoutes, ...modulePageRoutes]

initProxyAuth()

/* Routes configuration */
const router = createBrowserRouter([
  {
    path: "/",
    element: <SessionGuard mode="guest" redirectUnauthenticated />,
    errorElement: <ErrorPage />,
  },
  {
    path: "/app",
    element: <SessionGuard mode="protected" />,
    children: [
      {
        element: <AppLayout />,
        children: appRoutes,
      },
    ],
  },
  {
    /* URL in QR codes with a label code; printed on labels, so it has to stay stable. */
    path: "/i/:code",
    element: <ScanRoute />,
    children: [{ index: true, element: <ScanCode /> }],
  },
  {
    /* URL in QR codes with the identifier; printed on labels, so it has to stay stable. */
    path: "/i/:inventory/:identifier",
    // A module's scan handler can show a public page instead of the login (publicpage).
    element: <ScanRoute />,
    children: [{ index: true, element: <ScanCode /> }],
  },
  {
    path: "/auth/reset",
    element: <SessionGuard mode="protected" />,
    children: [{ index: true, element: <ResetCredentialsPage /> }],
  },
  {
    path: "/auth",
    element: <SessionGuard mode="guest" />,
    children: [
      {
        path: "login",
        element: <LoginPage />,
      },
      {
        path: "signup",
        element: <SignupPage />,
      },
    ],
  }
]);


createRoot(document.getElementById('root')!).render(
  <StrictMode>
  <TooltipProvider>
    <MobileZoomControl />
    <StandaloneTopCover />
    <RouterProvider router={router} />
    <ProxyLoginDialog />
  </TooltipProvider>
  </StrictMode>,
)
