import { createContext, useContext } from "react";

export const ToastContext = createContext(null);

/** toast.success / toast.error / toast.info (title, description?) */
export function useToast() {
  return useContext(ToastContext);
}
