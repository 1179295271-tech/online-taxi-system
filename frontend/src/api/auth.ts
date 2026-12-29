import { get, post, type Types } from "./http";
export const login = (body: Types["Credentials"]) =>
  post<Types["SessionInfo"]>("/auth/login", body);
export const logout = () => post<boolean>("/auth/logout");
export const me = () => get<Types["Profile"]>("/me");
export const health = () => get<Types["Health"]>("/health");

export const requestSms = (body: Types["SmsRequest"]) =>
  post<Types["SmsChallengeInfo"]>("/auth/sms", body);
export const registerAccount = (body: Types["Registration"]) =>
  post<Types["RegisteredAccount"]>("/auth/register", body);
