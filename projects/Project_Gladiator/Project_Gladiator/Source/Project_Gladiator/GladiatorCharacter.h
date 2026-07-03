#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Character.h"
#include "GladiatorCharacter.generated.h"

UENUM(BlueprintType)
enum class EGladiatorLimb : uint8
{
    Head,
    Chest,
    Arms,
    Legs
};

UCLASS()
class PROJECT_GLADIATOR_API AGladiatorCharacter : public ACharacter
{
    GENERATED_BODY()

public:
    AGladiatorCharacter();

    virtual void Tick(float DeltaTime) override;

    UFUNCTION(BlueprintCallable)
    void SetInputStickVector(FVector2D StickVector);

    UFUNCTION(BlueprintCallable)
    void ApplyLimbDamage(EGladiatorLimb Limb, float IncomingImpactForce, bool bSecutorHeavyHelmActive);

    UFUNCTION(BlueprintCallable)
    void CheckRefereeClimax();

protected:
    virtual void BeginPlay() override;

private:
    float CoreHealth = 100.0f;
    float StaminaPool = 100.0f;
    float PopularityPercent = 0.0f;

    float HeavyGearMassLbs = 40.2f;
    float ExhaustionTimer = 8.32f;

    FVector2D RawStickVector = FVector2D::ZeroVector;
    float UnclampedInputAngleDegrees = 0.0f;

    void TriggerMercyLiveState();
    void TriggerExecutionState();
};
