import { get, patch, post, type Types } from "./http";
export const login = (body: Types["Credentials"]) =>
  post<Types["SessionInfo"]>("/auth/login", body);
export const logout = () => post<boolean>("/auth/logout");
export const me = () => get<Types["Profile"]>("/me");
export const health = () => get<Types["Health"]>("/health");

export const requestSms = (body: Types["SmsRequest"]) =>
  post<Types["SmsChallengeInfo"]>("/auth/sms", body);
export const requestPhoneChangeSms = (body: Types["PhoneChangeSms"]) =>
  post<Types["SmsChallengeInfo"]>("/me/phone/sms", body);
export const registerAccount = (body: Types["Registration"]) =>
  post<Types["RegisteredAccount"]>("/auth/register", body);

export const updateProfile = (body: Types["ProfileUpdate"]) =>
  patch<Types["Profile"]>("/me", body);

export function uploadPrivateFile(
  file: File,
  purpose: Types["Body_upload_file_api_v1_files_post"]["purpose"],
) {
  const data = new FormData();
  data.append("file", file);
  data.append("purpose", purpose);
  return post<Types["PrivateFileInfo"]>("/files", data);
}

export const submitIdentity = (body: Types["IdentitySubmission"]) =>
  post<Types["IdentityReview"]>("/me/identity", body);
