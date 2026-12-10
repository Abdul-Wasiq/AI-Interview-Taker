from auth import sign_in

result = sign_in(
    email="abdulwasiq651@gmail.com",
    password="Test1234!"
)

print("User:", result.user.id)
print("JWT:", result.session.access_token)