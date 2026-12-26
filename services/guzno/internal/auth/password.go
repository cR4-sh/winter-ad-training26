package auth

import (
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
)

func HashPassword(password string) string {
	digest := sha256.Sum256([]byte(password))
	return hex.EncodeToString(digest[:])
}

func PasswordMatches(expected, password string) bool {
	return subtle.ConstantTimeCompare([]byte(expected), []byte(HashPassword(password))) == 1
}
