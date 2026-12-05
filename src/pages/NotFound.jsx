import { Link } from "react-router-dom";
import Logo from "../components/Logo";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-6 bg-bg px-5 text-center">
      <Logo />
      <div>
        <p className="font-display text-7xl font-semibold text-gradient">404</p>
        <h1 className="mt-3 text-2xl font-semibold">This page isn't in the syllabus</h1>
        <p className="mt-2 text-muted">The link may be wrong, or the page has moved.</p>
      </div>
      <div className="flex gap-3">
        <Link to="/dashboard" className="btn btn-primary btn-md">Go to dashboard</Link>
        <Link to="/" className="btn btn-secondary btn-md">Home</Link>
      </div>
    </div>
  );
}
