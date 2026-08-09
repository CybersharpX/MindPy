"""
Minecraft authentication via Microsoft OAuth2.

Supports:
- Device code flow (no browser required for automation)
- Xbox Live authentication
- Minecraft Java Edition profile retrieval
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

import aiohttp

# Microsoft / Xbox / Minecraft auth endpoints
_MS_CLIENT_ID = "00000000402b5328"  # Official Minecraft client ID
_MS_DEVICE_AUTH_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode"
_MS_TOKEN_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
_XBL_AUTH_URL = "https://user.auth.xboxlive.com/user/authenticate"
_XSTS_AUTH_URL = "https://xsts.auth.xboxlive.com/xsts/authorize"
_MC_AUTH_URL = "https://api.minecraftservices.com/authentication/login_with_xbox"
_MC_PROFILE_URL = "https://api.minecraftservices.com/minecraft/profile"


@dataclass
class AuthProfile:
    """
    Authenticated Minecraft profile.

    Contains all credentials needed to join a server in online mode.
    """

    username: str
    uuid: str
    access_token: str
    refresh_token: str | None = None
    expires_at: float = field(default_factory=time.time)

    def is_expired(self) -> bool:
        """Check if the access token has expired."""
        return time.time() >= self.expires_at - 60  # 60s buffer


class MicrosoftAuth:
    """
    Handles Microsoft OAuth2 + Xbox Live + Minecraft authentication.

    Uses the Device Code Flow which does not require a browser redirect,
    making it suitable for automation and CLI use.
    """

    def __init__(self, client_id: str = _MS_CLIENT_ID) -> None:
        self._client_id = client_id
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> MicrosoftAuth:
        self._session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, *_) -> None:
        if self._session:
            await self._session.close()

    def _session_or_raise(self) -> aiohttp.ClientSession:
        if self._session is None:
            raise RuntimeError("MicrosoftAuth must be used as an async context manager")
        return self._session

    async def start_device_flow(self) -> dict:
        """
        Start the device code flow.

        Returns:
            Device flow response containing 'user_code', 'verification_uri',
            'device_code', 'expires_in', 'interval'.
        """
        session = self._session_or_raise()
        async with session.post(
            _MS_DEVICE_AUTH_URL,
            data={
                "client_id": self._client_id,
                "scope": "XboxLive.signin offline_access",
            },
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def poll_device_flow(
        self,
        device_code: str,
        interval: int = 5,
        timeout: int = 300,
    ) -> dict:
        """
        Poll for the Microsoft token after user completes device flow.

        Args:
            device_code: Device code from start_device_flow()
            interval: Polling interval in seconds
            timeout: Maximum wait time in seconds

        Returns:
            Token response containing 'access_token' and 'refresh_token'.
        """
        session = self._session_or_raise()
        deadline = time.time() + timeout

        while time.time() < deadline:
            await asyncio.sleep(interval)
            async with session.post(
                _MS_TOKEN_URL,
                data={
                    "client_id": self._client_id,
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "device_code": device_code,
                },
            ) as resp:
                data = await resp.json()
                if "error" in data:
                    if data["error"] == "authorization_pending":
                        continue
                    elif data["error"] == "slow_down":
                        interval += 5
                        continue
                    else:
                        description = data.get("error_description", "")
                        raise RuntimeError(f'Device flow error: {data["error"]}: {description}')
                return data

        raise TimeoutError("Device flow timed out")

    async def refresh_microsoft_token(self, refresh_token: str) -> dict:
        """
        Refresh a Microsoft access token.

        Args:
            refresh_token: Refresh token from previous auth

        Returns:
            New token response.
        """
        session = self._session_or_raise()
        async with session.post(
            _MS_TOKEN_URL,
            data={
                "client_id": self._client_id,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "scope": "XboxLive.signin offline_access",
            },
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def authenticate_xbox_live(self, ms_access_token: str) -> dict:
        """
        Authenticate with Xbox Live.

        Args:
            ms_access_token: Microsoft access token

        Returns:
            XBL response containing Token and DisplayClaims.
        """
        session = self._session_or_raise()
        async with session.post(
            _XBL_AUTH_URL,
            json={
                "Properties": {
                    "AuthMethod": "RPS",
                    "SiteName": "user.auth.xboxlive.com",
                    "RpsTicket": f"d={ms_access_token}",
                },
                "RelyingParty": "http://auth.xboxlive.com",
                "TokenType": "JWT",
            },
            headers={"Accept": "application/json"},
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def authenticate_xsts(self, xbl_token: str) -> dict:
        """
        Obtain XSTS token for Minecraft.

        Args:
            xbl_token: Xbox Live token

        Returns:
            XSTS response containing Token and DisplayClaims.
        """
        session = self._session_or_raise()
        async with session.post(
            _XSTS_AUTH_URL,
            json={
                "Properties": {
                    "SandboxId": "RETAIL",
                    "UserTokens": [xbl_token],
                },
                "RelyingParty": "rp://api.minecraftservices.com/",
                "TokenType": "JWT",
            },
            headers={"Accept": "application/json"},
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def authenticate_minecraft(self, xsts_token: str, user_hash: str) -> dict:
        """
        Obtain Minecraft access token.

        Args:
            xsts_token: XSTS token
            user_hash: uhs from XBL DisplayClaims

        Returns:
            Minecraft auth response containing 'access_token'.
        """
        session = self._session_or_raise()
        async with session.post(
            _MC_AUTH_URL,
            json={
                "identityToken": f"XBL3.0 x={user_hash};{xsts_token}",
            },
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def get_minecraft_profile(self, mc_access_token: str) -> dict:
        """
        Retrieve the Minecraft profile (UUID, username).

        Args:
            mc_access_token: Minecraft access token

        Returns:
            Profile dict with 'id', 'name', 'skins', 'capes'.
        """
        session = self._session_or_raise()
        async with session.get(
            _MC_PROFILE_URL, headers={"Authorization": f"Bearer {mc_access_token}"}
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def full_auth_from_microsoft_token(
        self, ms_access_token: str, refresh_token: str | None = None
    ) -> AuthProfile:
        """
        Complete full auth flow from a Microsoft access token.

        Args:
            ms_access_token: Microsoft access token
            refresh_token: Optional refresh token to store in profile

        Returns:
            Authenticated AuthProfile
        """
        # Xbox Live
        xbl = await self.authenticate_xbox_live(ms_access_token)
        xbl_token = xbl["Token"]
        user_hash = xbl["DisplayClaims"]["xui"][0]["uhs"]

        # XSTS
        xsts = await self.authenticate_xsts(xbl_token)
        xsts_token = xsts["Token"]

        # Minecraft
        mc_auth = await self.authenticate_minecraft(xsts_token, user_hash)
        mc_token = mc_auth["access_token"]
        expires_in = mc_auth.get("expires_in", 86400)

        # Profile
        profile = await self.get_minecraft_profile(mc_token)

        return AuthProfile(
            username=profile["name"],
            uuid=profile["id"],
            access_token=mc_token,
            refresh_token=refresh_token,
            expires_at=time.time() + expires_in,
        )

    async def device_flow_auth(self, progress_callback=None) -> AuthProfile:
        """
        Full authentication via device code flow.

        Args:
            progress_callback: Optional async callable(message: str) for UI updates.
                               Called with the user_code and verification_uri.

        Returns:
            Authenticated AuthProfile.
        """
        # 1. Start device flow
        device = await self.start_device_flow()
        user_code = device["user_code"]
        verification_uri = device["verification_uri"]
        device_code = device["device_code"]
        interval = device.get("interval", 5)

        message = (
            f"To authenticate:\n"
            f"  1. Visit: {verification_uri}\n"
            f"  2. Enter code: {user_code}"
        )
        if progress_callback:
            await progress_callback(message)
        else:
            print(message)

        # 2. Poll for Microsoft token
        ms_tokens = await self.poll_device_flow(device_code, interval)
        ms_token = ms_tokens["access_token"]
        refresh_token = ms_tokens.get("refresh_token")

        # 3. Complete full auth
        return await self.full_auth_from_microsoft_token(ms_token, refresh_token)
