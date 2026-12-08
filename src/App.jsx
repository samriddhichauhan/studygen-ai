import { BrowserRouter as Router, Routes, Route, useLocation } from "react-router-dom";
import { useEffect } from "react";
import AppShell from "./components/AppShell";
import Home from "./pages/Home";
import Upload from "./pages/Upload";
import Dashboard from "./pages/Dashboard";
import Workspace from "./pages/Workspace";
import NotFound from "./pages/NotFound";
import Progress from "./pages/Progress";
import Revise from "./pages/Revise";

const TITLES = { "/": "StudyGen: study smarter", "/dashboard": "Dashboard · StudyGen", "/upload": "Upload · StudyGen",
  "/progress": "Progress · StudyGen",
  "/revise": "Revise flashcards · StudyGen",
};

function TitleSync() {
  const { pathname } = useLocation();
  useEffect(() => {
    if (!pathname.startsWith("/study/")) document.title = TITLES[pathname] || "StudyGen";
  }, [pathname]);
  return null;
}

function App() {
  return (
    <Router>
      <TitleSync />
      <Routes>
        <Route path="/" element={<Home />} />
        <Route element={<AppShell />}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/upload" element={<Upload />} />
          <Route path="/study/:id" element={<Workspace />} />
          <Route path="/progress" element={<Progress />} />
          <Route path="/revise" element={<Revise />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Router>
  );
}

export default App;
