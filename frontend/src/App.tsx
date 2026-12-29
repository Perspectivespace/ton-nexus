import { lazy, Suspense } from "react";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { Layout } from "@/components/Layout";
import { Home } from "@/pages/Home";
import { Alias, ALIASES, route } from "@/lib/routes";

// Витрина набора компонентов — только в dev-сборке, в прод не попадает
const Kit = import.meta.env.DEV ? lazy(() => import("@/pages/Kit")) : null;

/** Главная — в стартовом чанке; разделы — отдельными чанками с предзагрузкой (lib/routes.tsx) */
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Home />} />
          <Route path="/miner" element={route("miner")} />
          <Route path="/tasks" element={route("tasks")} />
          <Route path="/tasks/new" element={route("taskCreate")} />
          <Route path="/tasks/mine" element={route("myTasks")} />
          <Route path="/tasks/:id" element={route("taskDetail")} />
          <Route path="/wallet" element={route("wallet")} />
          <Route path="/referrals" element={route("referrals")} />
          <Route path="/help" element={route("help")} />
          <Route path="/support" element={route("support")} />
          <Route path="/achievements" element={route("achievements")} />
          <Route path="/achievements/wall" element={route("achWall")} />
          <Route path="/wheel" element={route("wheel")} />
          <Route path="/owner" element={route("owner")} />
          <Route path="/owner-calc" element={route("ownerCalc")} />
          <Route path="/owner/users" element={route("ownerUsers")} />
          <Route path="/owner/users/:id" element={route("ownerUserCard")} />
          <Route path="/inbox" element={route("inbox")} />
          <Route path="/withdraws" element={route("withdraws")} />
          <Route path="/owner-guide" element={route("ownerGuide")} />
          <Route path="/deploy" element={route("deploy")} />
          <Route path="/roles" element={route("roles")} />
          <Route path="/tower" element={route("tower")} />
          <Route path="/tower/top" element={route("towerTop")} />
          <Route path="/arena" element={route("arena")} />
          <Route path="/arena/history" element={route("arenaHistory")} />
          <Route path="/arena/:id" element={route("arenaRoom")} />
          <Route path="/ratings" element={route("ratings")} />
          <Route path="/ads" element={route("cityAds")} />
          <Route path="/district" element={route("district")} />
          {/* старые/короткие адреса: /earn, /profile, /upgrade (шторка на Майнере) */}
          {Object.keys(ALIASES).map((p) => (
            <Route key={p} path={p} element={<Alias />} />
          ))}
          {Kit && (
            <Route
              path="/kit"
              element={
                <Suspense fallback={null}>
                  <Kit />
                </Suspense>
              }
            />
          )}
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
