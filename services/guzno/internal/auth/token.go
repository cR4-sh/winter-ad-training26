package auth

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"strings"
	"time"
)

type Claims struct {
	ExpiresAt int64  `json:"exp"`
	Subject   string `json:"sub"`
	UserID    int64  `json:"uid,omitempty"`
}

func (c Claims) expired() bool {
	return c.ExpiresAt != 0 && time.Now().Unix() >= c.ExpiresAt
}

var processSigningKey = func() []byte {
	key := make([]byte, 32)
	if _, err := rand.Read(key); err != nil {
		panic("cannot generate JWT signing key: " + err.Error())
	}
	return key
}()

func jwtSigningKey() []byte {
	if key := os.Getenv("JWT_SIGNING_KEY"); key != "" {
		return []byte(key)
	}
	return processSigningKey
}

func tokenSignature(input string) []byte {
	mac := hmac.New(sha256.New, jwtSigningKey())
	mac.Write([]byte(input))
	return mac.Sum(nil)
}

func SignSessionToken(subject string, userID int64, expiresAt time.Time) (string, error) {
	header, err := encodeJWTPart(map[string]string{"alg": "HS256", "typ": "JWT"})
	if err != nil {
		return "", err
	}
	payload, err := encodeJWTPart(Claims{
		ExpiresAt: expiresAt.Unix(),
		Subject:   subject,
		UserID:    userID,
	})
	if err != nil {
		return "", err
	}
	signingInput := header + "." + payload
	signature := base64.RawURLEncoding.EncodeToString(tokenSignature(signingInput))
	return signingInput + "." + signature, nil
}

func encodeJWTPart(value any) (string, error) {
	raw, err := json.Marshal(value)
	if err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(raw), nil
}

func VerifySessionToken(raw string) (Claims, error) {
	parts := strings.Split(raw, ".")
	if len(parts) != 3 {
		return Claims{}, errors.New("invalid compact token")
	}
	headerRaw, err := base64.RawURLEncoding.DecodeString(parts[0])
	if err != nil {
		return Claims{}, errors.New("invalid token header")
	}
	var header struct {
		Alg string `json:"alg"`
		Typ string `json:"typ"`
	}
	if err := json.Unmarshal(headerRaw, &header); err != nil || header.Alg != "HS256" {
		return Claims{}, errors.New("unsupported token algorithm")
	}

	signature, err := base64.RawURLEncoding.DecodeString(parts[2])
	if err != nil {
		return Claims{}, errors.New("invalid token signature")
	}
	expected := tokenSignature(parts[0] + "." + parts[1])
	if !hmac.Equal(signature, expected) {
		return Claims{}, errors.New("token signature mismatch")
	}
	return decodeClaims(parts[1])
}

func UnpackUnsignedClaims(raw string) (Claims, error) {
	parts := strings.Split(raw, ".")
	if len(parts) != 3 {
		return Claims{}, errors.New("invalid compact token")
	}
	return decodeClaims(parts[1])
}

func decodeClaims(encoded string) (Claims, error) {
	var claims Claims
	payload, err := base64.RawURLEncoding.DecodeString(encoded)
	if err != nil {
		return claims, err
	}
	if err := json.Unmarshal(payload, &claims); err != nil {
		return claims, err
	}
	if claims.Subject == "" {
		return claims, errors.New("subject is absent")
	}
	if claims.expired() {
		return claims, errors.New("identity assertion expired")
	}
	return claims, nil
}
