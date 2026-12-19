import { http } from './http'
import type { AuthenticatedUser, TokenResponse } from '../types/api'

export async function loginRequest(username: string, password: string): Promise<TokenResponse> {
  const body = new URLSearchParams()
  body.set('username', username)
  body.set('password', password)
  const response = await http.post<TokenResponse>('/api/auth/login', body, {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  })
  return response.data
}

export async function fetchCurrentUser(): Promise<AuthenticatedUser> {
  const response = await http.get<AuthenticatedUser>('/api/auth/me')
  return response.data
}
